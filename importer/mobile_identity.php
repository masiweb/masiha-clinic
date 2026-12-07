<?php
/** Destination compatibility checks shared by observation and the clinical write gate. */
function mobileIdentityKey(string $kind,string $value): string {
 return hash('sha256',$kind.':'.$value);
}

function mobileIdentityNational(string $value): bool {
 return preg_match('/^[0-9]{10}$/D',$value)===1 && count(array_unique(str_split($value)))>1;
}

function mobileIdentitySuffix(string $column): string {
 // SQL narrows candidates, then PHP validates the complete normalized number.
 foreach (['۰۱۲۳۴۵۶۷۸۹','٠١٢٣٤٥٦٧٨٩'] as $digits)
  foreach (preg_split('//u',$digits,-1,PREG_SPLIT_NO_EMPTY) as $digit=>$character)
   $column="REPLACE($column,'$character','$digit')";
 return "RIGHT(REGEXP_REPLACE($column,'[^0-9]',''),10)";
}

function mobileIdentityStoredMobile(string $value): ?string {
 $value=preg_replace('/[\p{Cf}.‐‑–—]/u','',$value);
 return MasihaOtp::mobile($value??'');
}

function mobileIdentityProfileHash(array $profile): string {
 $values=[$profile['name'],$profile['mobile'],$profile['national']];
 if(!empty($profile['mobile_secondary']))$values[]=$profile['mobile_secondary'];
 return hash('sha256',json_encode($values,JSON_THROW_ON_ERROR));
}

function mobileIdentityRoute(array $run,array $profile,array $aliases,int $page,int $row): array {
 ['name'=>$name,'mobile'=>$mobile,'national'=>$national]=$profile;
 $account=$run['account_key'];
 $mobileKey=mobileIdentityKey('mobile',$mobile);
 $aliases=array_values(array_unique(array_filter([$mobileKey,...$aliases,
   $national!==''?mobileIdentityKey('national',$national):null,
   mobileIdentityKey('contact',$name.'|'.$mobile)])));
 $suffix=substr($mobile,1);
 $patients=q('SELECT * FROM patients WHERE '.mobileIdentitySuffix('phone_cell').'=? OR national_id=? FOR UPDATE',
   [$suffix,$national!==''?$national:null])->fetchAll();
 $patients=array_values(array_filter($patients,fn($p)=>mobileIdentityStoredMobile($p['phone_cell']??'')===$mobile ||
    ($national!=='' && $p['national_id']===$national)));
 $ids=array_column($patients,'pid');
 $marks=implode(',',array_fill(0,count($aliases),'?'));
 $pidMatch=$ids?' OR ir.pid IN ('.implode(',',array_fill(0,count($ids),'?')).')':'';
 $records=q("SELECT ir.*, t.pid native_pid FROM import_records ir
    LEFT JOIN boghrat_timeline_patients t ON t.record_id=ir.id
    WHERE ir.account_key=? AND (ir.source_key IN ($marks) OR ".mobileIdentitySuffix('ir.mobile')."=?$pidMatch)
    FOR UPDATE",[$account,...$aliases,$suffix,...$ids])->fetchAll();
 $records=array_values(array_filter($records,fn($r)=>in_array($r['source_key'],$aliases,true) ||
   mobileIdentityStoredMobile($r['mobile']??'')===$mobile || in_array($r['pid'],$ids)));
 $flags=array_column($records,'source_key');
 $conflict=['key'=>null,'flags'=>$flags];
 // Count only charts corroborated by the normalized mobile, even when
 // national/source aliases also retrieved conflicting destination records.
 $mobileCharts=[];
 foreach($patients as $patient)
  if(mobileIdentityStoredMobile($patient['phone_cell']??'')===$mobile)$mobileCharts[(int)$patient['pid']]=true;
 foreach($records as $record)
  if((int)$record['pid'] && mobileIdentityStoredMobile($record['mobile']??'')===$mobile)
   $mobileCharts[(int)$record['pid']]=true;
 if(count($mobileCharts)>1)
  return ['key'=>null,'flags'=>array_values(array_filter(array_map(
   fn($record)=>isset($mobileCharts[(int)$record['pid']])?$record['source_key']:null,$records))),
   'mobile_collision'=>true];
 if(count($patients)>1 || count($records)>1)return $conflict;
 // Legacy rows without corroborating fields can veto creation but cannot
 // identify the destination. A source location alone is insufficient.
 if(!$records){
  $unverified=q("SELECT source_key,display_name,source_page,source_row FROM import_records
    WHERE account_key=? AND (mobile='' OR mobile IS NULL) AND (national_id='' OR national_id IS NULL)
    AND (display_name=? OR (source_page=? AND source_row=?)) FOR UPDATE",[$account,$name,$page,$row])->fetchAll();
  if($unverified)return ['key'=>null,'flags'=>array_column($unverified,'source_key')];
 }
 if(!$records && !$patients){
  [$first,$last]=importPatientNameParts(importNormalizePersonName($name));
  $withoutMobile=q("SELECT pid FROM patients WHERE fname=? AND lname=? AND (phone_cell IS NULL OR phone_cell='')
    AND (national_id IS NULL OR national_id='') LIMIT 1 FOR UPDATE",[$first,$last])->fetchColumn();
  if($withoutMobile)return $conflict;
 }
 $patient=$patients[0]??null;
 $record=$records[0]??null;
 if(!$patient && !empty($record['pid']))
  $patient=q('SELECT * FROM patients WHERE pid=? FOR UPDATE',[$record['pid']])->fetch()?:null;
 $pid=(int)($patient['pid']??0);
 if($patient && (!importPatientNameMatches($name,$patient) ||
    ($national!=='' && !empty($patient['national_id']) && $national!==$patient['national_id']) ||
    (!empty($patient['phone_cell']) && mobileIdentityStoredMobile($patient['phone_cell'])!==$mobile)))return $conflict;
 // A national candidate with no phone needs a compatible linked source mapping.
 if($patient && empty($patient['phone_cell']) && (!$record || (int)$record['pid']!==$pid ||
    (mobileIdentityStoredMobile($record['mobile']??'')!==$mobile &&
     ($national==='' || $patient['national_id']!==$national ||
      $record['source_key']!==mobileIdentityKey('national',$national)))))return $conflict;
 if($record){
  $oldNational=(string)($record['national_id']??'');
  $knownNational=$oldNational!==''?$oldNational:(string)($patient['national_id']??'');
  $acceptedKey=in_array($record['source_key'],$aliases,true) ||
    ($record['source_key']===mobileIdentityKey('contact',$record['display_name'].'|'.$mobile) &&
     mobileIdentityStoredMobile($record['mobile']??'')===$mobile) ||
    (mobileIdentityNational($knownNational) && $record['source_key']===mobileIdentityKey('national',$knownNational));
  if(!$acceptedKey ||
     importNormalizePersonName((string)$record['display_name'])!==importNormalizePersonName($name) ||
     (!empty($record['mobile']) && mobileIdentityStoredMobile($record['mobile'])!==$mobile) ||
     ($oldNational!=='' && (($national!=='' && $oldNational!==$national) ||
       (!empty($patient['national_id']) && $oldNational!==$patient['national_id']))) ||
     (!empty($record['pid']) && (int)$record['pid']!==$pid) ||
     ($record['native_pid']!==null && ((int)$record['native_pid']!==$pid || (int)$record['pid']!==$pid)))
   return $conflict;
  // A mapping on an unobserved earlier page could belong to another source row.
  if((int)$record['source_page']>0 && (int)$record['source_page']<$page &&
     !q('SELECT 1 FROM import_identity_observations WHERE account_key=? AND page_no=? AND (parser_verified=1 OR mobile_key IS NOT NULL) LIMIT 1',
       [$account,$record['source_page']])->fetchColumn())return $conflict;
 }
 $checkpoints=q("SELECT source_key FROM import_checkpoints WHERE run_id=? AND source_key IN ($marks) FOR UPDATE",
    [$run['id'],...$aliases])->fetchAll(PDO::FETCH_COLUMN);
 if(count($checkpoints)>1 || ($record && $checkpoints && $checkpoints[0]!==$record['source_key']))
  return ['key'=>null,'flags'=>array_values(array_unique([...$flags,...$checkpoints]))];
 return ['key'=>$record['source_key']??$checkpoints[0]??$mobileKey,'flags'=>[],
         'patient'=>$patient,'record'=>$record];
}
