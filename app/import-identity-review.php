<?php

function importIdentityReviewCount(string $account): int {
 return (int)q('SELECT COUNT(*) FROM import_identity_reviews WHERE account_key=? AND parser_artifact_at IS NULL AND applied_at IS NULL',[$account])->fetchColumn();
}

function importIdentityReviewAction(): void {
 global $db;
 $id=num('review_id',1);
 $decision=val('decision',12,true);
 $revision=val('revision',64,true);
 $version=num('decision_version');
 if(!in_array($decision,['pending','separate','same'],true))throw new DomainException('تصمیم نامعتبر است.');
 $db->beginTransaction();
 q('SELECT id FROM import_connections WHERE id=1 FOR UPDATE');
 if(q("SELECT 1 FROM import_runs WHERE status='running' LIMIT 1")->fetchColumn())
  throw new DomainException('برای ثبت تصمیم، ابتدا انتقال را متوقف کنید.');
 $case=q('SELECT * FROM import_identity_reviews WHERE id=? AND account_key=? FOR UPDATE',[$id,importAccount(importConfig())])->fetch();
 if(!$case||$case['parser_artifact_at']!==null||!hash_equals($case['revision'],$revision)||(int)$case['decision_version']!==$version)
  throw new DomainException('شواهد فهرست تغییر کرده‌اند. صفحه را دوباره بارگذاری کنید.');
 $evidence=[];
 if($decision!=='pending'){
  $expected=$decision==='same'?1:(int)$case['member_count'];
  $ids=preg_split('/[\s,،]+/u',trim(MasihaOtp::digits(val('national_ids',max(4000,16*$expected),true))),-1,PREG_SPLIT_NO_EMPTY);
  if(count($ids)!==$expected||count(array_unique($ids))!==$expected||
     array_filter($ids,fn($value)=>!preg_match('/^[0-9]{10}$/D',$value)||count(array_unique(str_split($value)))===1))
   throw new DomainException('برای یک بیمار یک کد ملی و برای بیماران جدا، برای هر ردیف یک کد ملی متفاوت وارد کنید.');
  $evidence=array_map(fn($national)=>hash('sha256','national:'.$national),$ids);
  sort($evidence,SORT_STRING);
 }
 q('UPDATE import_identity_reviews SET decision=?,evidence=?,decision_version=decision_version+1,decided_by=?,decided_at=NOW(),applied_at=NULL WHERE id=?',
   [$decision,json_encode($evidence,JSON_THROW_ON_ERROR),user()['id'],$id]);
 $latest=q('SELECT id,status FROM import_runs WHERE account_key=? ORDER BY id DESC LIMIT 1',[$case['account_key']])->fetch();
 if($latest&&$latest['status']==='complete')
  q("UPDATE import_runs SET status='blocked',message='تصمیم هویت برای تطبیق دوباره ثبت شد.' WHERE id=?",[$latest['id']]);
 audit('import_identity_review_'.$decision,$id);
 $db->commit();
 flash('تصمیم ثبت شد. تطبیق با پرونده‌های منبع هنگام ادامه دستی انتقال انجام می‌شود.');
 go('/imports');
}

function importIdentityReviewPanel(string $account): void {
 $pending=importIdentityReviewCount($account);
 $reviewPage=max(1,(int)($_GET['review_page']??1));
 $offset=min(100000000,$reviewPage-1)*25;
 $cases=q('SELECT * FROM import_identity_reviews WHERE account_key=? AND parser_artifact_at IS NULL ORDER BY (applied_at IS NOT NULL), id LIMIT 25 OFFSET '.$offset,[$account])->fetchAll();
 echo '<section class="panel form-panel"><h2>بررسی دستی هویت بیماران</h2><p>حل‌نشده: <strong>'.fa($pending).'</strong></p>';
 foreach($cases as $case){
  $locations=[];
  foreach(json_decode($case['locations'],true,512,JSON_THROW_ON_ERROR) as [$page,$row])
   $locations[]='صفحه '.fa($page).'، ردیف '.fa($row+1);
  echo '<details'.($case['applied_at']?'':' open').'><summary>مورد '.fa($case['id']).' · '.e(implode(' / ',$locations)).'</summary>';
  echo '<p>'.e($case['applied_at']?($case['mobile_reassessed_at']?'هویت با شماره همراه دوباره تأیید شد':'تطبیق و انتقال تأیید شد'):($case['decision']==='pending'?'در انتظار بررسی':'در انتظار تطبیق شواهد و انتقال')).'</p>';
  if(!$case['applied_at']){
   $linked=q('SELECT id FROM import_records WHERE account_key=? AND pid IS NOT NULL
      AND (source_key=? OR JSON_CONTAINS(?,JSON_QUOTE(source_key))) ORDER BY id',
      [$account,$case['source_key'],$case['member_keys']])->fetchAll(PDO::FETCH_COLUMN);
   foreach($linked as $record)
    echo '<p><a href="?record='.(int)$record.'">پروندهٔ متصل نیازمند بررسی · '.fa($record).'</a></p>';
  }
  formstart('import_identity_review');
  hidden('review_id',$case['id']);
  hidden('revision',$case['revision']);
  hidden('decision_version',$case['decision_version']);
  echo '<label>تصمیم <select name="decision">';
  foreach(['pending'=>'در انتظار بررسی','separate'=>'بیماران جدا','same'=>'یک بیمار تأییدشده'] as $value=>$label)
   echo '<option value="'.$value.'"'.($case['decision']===$value?' selected':'').'>'.$label.'</option>';
  echo '</select></label>';
  $inputId='review-evidence-'.(int)$case['id'];
  echo '<div class="field"><label for="'.$inputId.'">کد ملی از اطلاعات شخصی بقراط</label><input id="'.$inputId.
   '" name="national_ids" type="text" autocomplete="off" aria-describedby="'.$inputId.'-hint">'.
   '<p class="hint" id="'.$inputId.'-hint">برای یک بیمار یک کد؛ برای بیماران جدا، کدهای متفاوت را با فاصله وارد کنید.</p></div>';
  formend('ثبت تصمیم','/imports');
  echo '</details>';
 }
 if($reviewPage>1)echo '<a href="?review_page='.($reviewPage-1).'">صفحه قبل</a> ';
 if(count($cases)===25)echo '<a href="?review_page='.($reviewPage+1).'">صفحه بعد</a>';
 echo '</section>';
 $technicalPage=max(1,(int)($_GET['technical_page']??1));
 $technicalOffset=min(100000000,$technicalPage-1)*25;
 $exceptions=q('SELECT page_no,row_no,technical_code FROM import_identity_observations
   WHERE account_key=? AND technical_code IS NOT NULL ORDER BY page_no,row_no LIMIT 25 OFFSET '.$technicalOffset,[$account])->fetchAll();
 $technical=importIdentityTechnicalCount($account);
 if($technical){
  echo '<section class="panel form-panel"><h2>خطاهای فنی تطبیق هویت</h2><p>حل‌نشده: <strong>'.fa($technical).'</strong></p><ul>';
  foreach($exceptions as $item)
   echo '<li>صفحه '.fa($item['page_no']).'، ردیف '.fa($item['row_no']+1).' · '.e($item['technical_code']).'</li>';
  echo '</ul>';
  if($technicalPage>1)echo '<a href="?technical_page='.($technicalPage-1).'">صفحه قبل</a> ';
  if($technicalOffset+25<$technical)echo '<a href="?technical_page='.($technicalPage+1).'">صفحه بعد</a>';
  echo '</section>';
 }
}

function importIdentityTechnicalCount(string $account): int {
 return (int)q('SELECT COUNT(*) FROM import_identity_observations WHERE account_key=? AND technical_code IS NOT NULL',
  [$account])->fetchColumn();
}

function importIdentityQuarantined(string $account,string $key,int $except=0): bool {
 // A reviewed legacy key must still go through the clinical identity gate.
 return (bool)q('SELECT 1 FROM import_identity_reviews WHERE account_key=? AND id<>? AND parser_artifact_at IS NULL AND (mobile_reassessed_at IS NULL OR applied_at IS NULL)
   AND (source_key=? OR JSON_CONTAINS(member_keys,JSON_QUOTE(?)))',[$account,$except,$key,$key])->fetchColumn();
}

function mobileIdentityHold(string $account,string $key,string $revision,array $locations,array $members): void {
 $case=q('SELECT * FROM import_identity_reviews WHERE account_key=? AND source_key=? FOR UPDATE',[$account,$key])->fetch();
 $members=array_values(array_unique(array_filter([...$members,$key,...($case?json_decode($case['member_keys'],true,512,JSON_THROW_ON_ERROR):[])])));
 sort($members,SORT_STRING);
 $membersJson=json_encode($members,JSON_THROW_ON_ERROR);
 if($case && count($locations)<(int)$case['member_count']){
  q('UPDATE import_identity_reviews SET member_keys=?,applied_at=NULL WHERE id=?',[$membersJson,$case['id']]);
  return;
 }
 $locationsJson=json_encode($locations,JSON_THROW_ON_ERROR);
 if(!$case){
  q("INSERT INTO import_identity_reviews(account_key,source_key,revision,locations,member_count,member_keys,evidence)
     VALUES(?,?,?,?,?,?,'[]')",[$account,$key,$revision,$locationsJson,count($locations),$membersJson]);
 }elseif($case['decided_at']!==null || $case['decision']!=='pending' || $case['mobile_reassessed_at']!==null){
  // Keep the decision bound to the exact evidence the operator saw.
  q('UPDATE import_identity_reviews SET member_keys=?,applied_at=NULL WHERE id=?',[$membersJson,$case['id']]);
 }else{
  q('UPDATE import_identity_reviews SET revision=?,locations=?,member_count=?,member_keys=?,applied_at=NULL
     WHERE id=?',[$revision,$locationsJson,count($locations),$membersJson,$case['id']]);
 }
}

function mobileIdentityReassessArtifacts(string $account,int $run,int $page,bool $missingPage=false): void {
 $artifacts=q('SELECT id,locations FROM import_identity_reviews WHERE account_key=?
   AND parser_artifact_at IS NOT NULL AND parser_superseded_at IS NULL FOR UPDATE',[$account])->fetchAll();
 foreach($artifacts as $artifact){
  $locations=json_decode($artifact['locations'],true,512,JSON_THROW_ON_ERROR);
  if(!array_filter($locations,fn($location)=>$missingPage?$location[0]>=$page:$location[0]===$page))continue;
  $verified=[];
  foreach($locations as [$number,$row]){
   $sighting=q('SELECT row_no,profile_hash,row_hash,technical_code FROM import_identity_observations
     WHERE account_key=? AND page_no=? AND parser_verified=1 ORDER BY (row_no=?) DESC LIMIT 1',
     [$account,$number,$row])->fetch();
   if(!$sighting && !($missingPage && $number>=$page))continue 2;
   $verified[]=[$number,$row,$sighting?:null];
  }
  q('UPDATE import_identity_reviews SET parser_superseded_at=NOW(),parser_superseded_run=?,applied_at=NOW(),
    mobile_reassessed_at=NOW(),mobile_reassessment_hash=? WHERE id=?',
    [$run,hash('sha256',json_encode($verified,JSON_THROW_ON_ERROR)),$artifact['id']]);
 }
}
