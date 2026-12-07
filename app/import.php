<?php
require_once __DIR__.'/import-identity-review.php';
require_once __DIR__.'/import-finance-review.php';
function importNeed():void{if(!user())go('/login');if(user()['role']!=='admin'){http_response_code(403);exit('انتقال اطلاعات فقط برای مدیر کلینیک مجاز است.');}}
function importConfig():array{return q('SELECT * FROM import_connections WHERE id=1')->fetch();}
// Boghrat's reception table numbers rows globally across pages (10 rows per page).
// The worker cursor remains zero-based within the selected page.
function importRowsPerPage():int{return 10;}
function importGlobalRowNumber(int $page,int $rowIndex):int{if($page<1||$rowIndex<0)throw new DomainException('نقطه شروع نامعتبر است.');return (($page-1)*importRowsPerPage())+$rowIndex+1;}
function importStartRowIndex(int $page,int $displayRow):int{
 if($page<1||$displayRow<1)throw new DomainException('صفحه و ردیف شروع باید مثبت باشند.');
 $first=(($page-1)*importRowsPerPage())+1;$last=$page*importRowsPerPage();
 if($displayRow<$first||$displayRow>$last)throw new DomainException('در صفحه '.fa($page).' شماره ردیف نمایشی باید بین '.fa($first).' تا '.fa($last).' باشد.');
 return $displayRow-$first;
}
function importUrl(string $v,string $kind):string{$u=parse_url($v);$host=$kind==='login'?'account.boghrat.com':'app.boghrat.com';if(!$u||($u['scheme']??'')!=='https'||($u['host']??'')!==$host||isset($u['user'])||isset($u['pass'])||isset($u['port'])||isset($u['fragment']))throw new DomainException('فقط آدرس HTTPS رسمی بقراط مجاز است.');if($kind==='source'&&!str_starts_with($u['path']??'','/clinic/secretary/reception'))throw new DomainException('آدرس فهرست مراجعین بخش پذیرش را وارد کنید.');return $v;}
function importEncrypt(string $v):string{global $config;$iv=random_bytes(12);$tag='';$out=openssl_encrypt($v,'aes-256-gcm',hash('sha256',$config['secret'].'/boghrat-import',true),OPENSSL_RAW_DATA,$iv,$tag,'masiha-import');if($out===false)throw new RuntimeException('encrypt');return base64_encode($iv.$tag.$out);}
function importDecrypt(string $v):string{global $config;$raw=base64_decode($v,true);if($raw===false||strlen($raw)<29)throw new RuntimeException('credential');$out=openssl_decrypt(substr($raw,28),'aes-256-gcm',hash('sha256',$config['secret'].'/boghrat-import',true),OPENSSL_RAW_DATA,substr($raw,0,12),substr($raw,12,16),'masiha-import');if($out===false)throw new RuntimeException('credential');return $out;}
function importAccount(array $c):string{return hash('sha256',$c['username'].'|'.$c['source_url'].'|'.$c['clinic_name']);}
function importStatus($s):string{return ['paused'=>'متوقف','running'=>'در صف / در حال انتقال','blocked'=>'نیازمند بررسی دسترسی یا ورود','error'=>'متوقف به دلیل خطا','limit'=>'سقف تعیین‌شده تکمیل شد','complete'=>'پایان فهرست','space'=>'توقف به دلیل فضای ذخیره‌سازی'][$s]??$s;}
function importPatientAutoEnabled():bool{return setting('import_auto_register','0')==='1';}
function importPatientNextNumber():int{$max=(int)q('SELECT COALESCE(MAX(pid),0)+1 FROM patients')->fetchColumn();$auto=(int)(q("SELECT AUTO_INCREMENT FROM information_schema.TABLES WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='patients'")->fetchColumn()?:1);return max(1,$max,$auto);}
function importSetPatientNextNumber(int $next):void{$minimum=(int)q('SELECT COALESCE(MAX(pid),0)+1 FROM patients')->fetchColumn();if($next<$minimum)throw new DomainException('شماره پرونده بعدی باید حداقل '.fa($minimum).' باشد؛ شماره‌های پرونده موجود تغییر داده نمی‌شوند.');q('ALTER TABLE patients AUTO_INCREMENT='.$next);setsetting('patient_case_start',(string)$next);}
function importPatientNameParts(string $name):array{$name=preg_replace('/\s+/u',' ',trim($name));if($name==='')return ['بدون نام',''];$parts=preg_split('/\s+/u',$name,-1,PREG_SPLIT_NO_EMPTY)?:[];if(count($parts)<=1)return [$name,''];$fname=(string)array_shift($parts);return [mb_substr($fname,0,80),mb_substr(implode(' ',$parts),0,100)];}
function importNormalizePersonName(string $name):string{
 $name=str_replace(['ي','ك','‌'],['ی','ک',' '],trim($name));
 $name=preg_replace('/^(?:آقای|اقای|خانم|جناب|دکتر)\s+/u','',$name);
 return mb_strtolower(preg_replace('/\s+/u',' ',$name));
}
function importPatientNameMatches(string $source,array $patient):bool{
 return importNormalizePersonName($source)!==''&&importNormalizePersonName($source)===importNormalizePersonName(trim((string)($patient['fname']??'')).' '.trim((string)($patient['lname']??'')));
}
function importProfileFromRecord(array $r):array{
 $payload=json_decode((string)($r['payload']??''),true)?:[];$profile=is_array($payload['profile']??null)?$payload['profile']:[];
 $text=preg_replace('/\s+/u',' ',(string)($payload['personal']??''));
 $pick=function(string $pattern)use($text):string{if($text!==''&&preg_match($pattern,$text,$m))return trim((string)$m[1]);return '';};
 $digits=fn($v)=>MasihaOtp::digits((string)$v);
 $fallback=[
  'mobile'=>$pick('/موبایل:\s*([0-9۰-۹٠-٩]+)/u'),
  'phone_home'=>$pick('/تلفن منزل:\s*([0-9۰-۹٠-٩]+)/u'),
  'referral_source'=>$pick('/معرف:\s*(.+?)(?=\s+ثبت در بقراط:|\s+ثبت در مطب:|\s+کد ملی:|$)/u'),
  'source_registered_jalali'=>$pick('/ثبت در بقراط:\s*([0-9۰-۹٠-٩\/\-]+)/u'),
  'clinic_registered_jalali'=>$pick('/ثبت در مطب:\s*([0-9۰-۹٠-٩\/\-]+)/u'),
  'national_id'=>$pick('/کد ملی:\s*([0-9۰-۹٠-٩]{10})/u'),
  'father_name'=>$pick('/نام پدر:\s*(.+?)(?=\s+وضعیت (?:تاهل|تأهل):|\s+تاریخ تولد:|$)/u'),
  'marital_status'=>$pick('/وضعیت (?:تاهل|تأهل):\s*(.+?)(?=\s+تاریخ تولد:|\s+آدرس:|$)/u'),
  'birth_jalali'=>$pick('/تاریخ تولد:\s*([0-9۰-۹٠-٩\/\-]+)/u'),
  'address'=>$pick('/آدرس:\s*(.+?)(?=\s+بیماری(?:\s+های|‌های)\s+خاص:|\s+assignment\s+فرم|$)/u'),
  'medical_conditions'=>$pick('/بیماری(?:\s+های|‌های)\s+خاص:\s*(.+?)(?=\s+-برچسب|\s+assignment\s+فرم|$)/u'),
  'occupation'=>$pick('/شغل:\s*(.+?)(?=\s+تحصیلات:|\s+قد:|\s+آدرس:|\s+بیماری(?:\s+های|‌های)\s+خاص:|$)/u'),
  'education'=>$pick('/تحصیلات:\s*(.+?)(?=\s+شغل:|\s+قد:|\s+آدرس:|\s+بیماری(?:\s+های|‌های)\s+خاص:|$)/u'),
  'height_cm'=>$pick('/قد:\s*([0-9۰-۹٠-٩]+)/u')
 ];
 foreach($fallback as $k=>$v)if(!isset($profile[$k])||trim((string)$profile[$k])==='')$profile[$k]=$v;
 $profile['mobile']=$digits($profile['mobile']??($r['mobile']??''));$profile['phone_home']=$digits($profile['phone_home']??'');$profile['national_id']=$digits($profile['national_id']??($r['national_id']??''));
 foreach(['source_registered_jalali','clinic_registered_jalali','birth_jalali'] as $k)$profile[$k]=$digits($profile[$k]??'');
 $profile['full_name']=trim((string)($profile['full_name']??($r['display_name']??'')));
 return $profile;
}
function importApplyProfileArrayToPatient(int $pid,array $x,int $actor):void{
 $p=q('SELECT * FROM patients WHERE pid=? FOR UPDATE',[$pid])->fetch();if(!$p)return;
 $mobile=MasihaOtp::mobile((string)($x['mobile']??''));$national=preg_match('/^\d{10}$/D',(string)($x['national_id']??''))?(string)$x['national_id']:null;
 if($mobile&&($p['phone_cell']??'')!==$mobile){$p['phone_cell']=$mobile;q('UPDATE patients SET phone_cell=? WHERE pid=?',[$mobile,$pid]);}
 if($national&&($p['national_id']??'')!==$national&&!q('SELECT pid FROM patients WHERE national_id=? AND pid<>?',[$national,$pid])->fetchColumn()){$p['national_id']=$national;q('UPDATE patients SET national_id=? WHERE pid=?',[$national,$pid]);}
 if(trim((string)($x['full_name']??''))!==''){[$fname,$lname]=importPatientNameParts((string)$x['full_name']);if($fname!==$p['fname']||$lname!==$p['lname']){q('UPDATE patients SET fname=?,lname=? WHERE pid=?',[$fname,$lname,$pid]);$p['fname']=$fname;$p['lname']=$lname;}}
 $dateMap=['DOB'=>MasihaJalali::fromPersianDate((string)($x['birth_jalali']??'')),'source_registered_date'=>MasihaJalali::fromPersianDate((string)($x['source_registered_jalali']??'')),'clinic_registered_date'=>MasihaJalali::fromPersianDate((string)($x['clinic_registered_jalali']??''))];
 foreach($dateMap as $field=>$value)if($value&&($p[$field]??null)!==$value){q("UPDATE patients SET $field=? WHERE pid=?",[$value,$pid]);$p[$field]=$value;}
 $textMap=['phone_home'=>[$x['phone_home']??'',30],'father_name'=>[$x['father_name']??'',160],'marital_status'=>[$x['marital_status']??'',30],'referral_source'=>[$x['referral_source']??'',160],'occupation'=>[$x['occupation']??'',160],'education'=>[$x['education']??'',160],'address'=>[$x['address']??'',2000],'medical_conditions'=>[$x['medical_conditions']??'',10000]];
 foreach($textMap as $field=>[$value,$max]){$value=mb_substr(trim((string)$value),0,$max);if($value!==''&&(string)($p[$field]??'')!==$value){q("UPDATE patients SET $field=? WHERE pid=?",[$value,$pid]);$p[$field]=$value;}}
 $height=MasihaOtp::digits((string)($x['height_cm']??''));if($height!==''&&ctype_digit($height)){$height=(int)$height;if($height>=30&&$height<=250&&(int)($p['height_cm']??0)!==$height){q('UPDATE patients SET height_cm=? WHERE pid=?',[$height,$pid]);$p['height_cm']=$height;}}
 q('INSERT INTO audit(actor,action,entity) VALUES(?,?,?)',[$actor,'import_patient_profile_sync',$pid]);
}
function importApplyProfileToPatient(int $pid,array $r,int $actor):void{importApplyProfileArrayToPatient($pid,importProfileFromRecord($r),$actor);}
function importRegisterRecord(int $id,int $actor):array{
 $r=q('SELECT * FROM import_records WHERE id=? FOR UPDATE',[$id])->fetch();if(!$r)return ['status'=>'missing'];
 if(importIdentityQuarantined($r['account_key'],$r['source_key']))return ['status'=>'conflict'];
 if($r['pid']){if(!q('SELECT 1 FROM boghrat_timeline_patients WHERE record_id=?',[$id])->fetchColumn())importApplyProfileToPatient((int)$r['pid'],$r,$actor);return ['status'=>'already','pid'=>(int)$r['pid']];}
 $x=importProfileFromRecord($r);$national=preg_match('/^\d{10}$/D',(string)($x['national_id']??''))?(string)$x['national_id']:null;$mobile=MasihaOtp::mobile((string)($x['mobile']??''));
 $byNational=$national?q('SELECT * FROM patients WHERE national_id=? FOR UPDATE',[$national])->fetch():false;
 $byMobile=false;if($mobile){$mobileRows=q('SELECT * FROM patients WHERE phone_cell=? FOR UPDATE',[$mobile])->fetchAll();$nameMatches=array_values(array_filter($mobileRows,fn($p)=>importPatientNameMatches((string)$r['display_name'],$p)));if(!$byNational&&count($nameMatches)>1)return ['status'=>'conflict'];if(count($nameMatches)===1)$byMobile=$nameMatches[0];}
 if(!$byNational&&$byMobile&&$national&&!empty($byMobile['national_id'])&&MasihaOtp::digits((string)$byMobile['national_id'])!==$national)return ['status'=>'conflict'];
 if($byNational&&$byMobile&&(int)$byNational['pid']!==(int)$byMobile['pid'])return ['status'=>'conflict'];$existing=$byNational?:$byMobile;
 if($existing){$pid=(int)$existing['pid'];q('UPDATE import_records SET pid=? WHERE id=?',[$pid,$id]);importApplyProfileToPatient($pid,$r,$actor);q('INSERT INTO audit(actor,action,entity) VALUES(?,?,?)',[$actor,'import_patient_linked',$pid]);return ['status'=>'linked','pid'=>$pid];}
 [$fname,$lname]=importPatientNameParts((string)$r['display_name']);
 q("INSERT INTO patients(fname,lname,phone_cell,national_id,address,notes,created_by) VALUES(?,?,?,?,?,'',?)",[$fname,$lname,$mobile,$national,mb_substr(trim((string)($x['address']??'')),0,2000),$actor]);
 $pid=(int)$GLOBALS['db']->lastInsertId();q('UPDATE import_records SET pid=? WHERE id=?',[$pid,$id]);importApplyProfileToPatient($pid,$r,$actor);q('INSERT INTO audit(actor,action,entity) VALUES(?,?,?)',[$actor,'import_patient_created',$pid]);return ['status'=>'created','pid'=>$pid];
}
function importRegisterPending(int $actor,int $limit=2000):array{global $db;$ids=q('SELECT id FROM import_records WHERE pid IS NULL ORDER BY id LIMIT '.max(1,min(10000,$limit)))->fetchAll(PDO::FETCH_COLUMN);$stats=['created'=>0,'linked'=>0,'already'=>0,'conflict'=>0,'missing'=>0];foreach($ids as $id){$db->beginTransaction();try{$x=importRegisterRecord((int)$id,$actor);$db->commit();$s=$x['status']??'missing';$stats[$s]=($stats[$s]??0)+1;if(!empty($x['pid']))importAttachMediaToPatient((int)$id,(int)$x['pid']);}catch(Throwable $ex){if($db->inTransaction())$db->rollBack();throw $ex;}}$stats['remaining']=(int)q('SELECT COUNT(*) FROM import_records WHERE pid IS NULL')->fetchColumn();return $stats;}
function importBackfillLinkedPatients(int $actor,int $limit=10000):int{global $db;$rows=q('SELECT r.id FROM import_records r WHERE r.pid IS NOT NULL AND NOT EXISTS (SELECT 1 FROM boghrat_timeline_patients m WHERE m.record_id=r.id) ORDER BY r.id LIMIT '.max(1,min(50000,$limit)))->fetchAll(PDO::FETCH_COLUMN);$n=0;foreach($rows as $id){$db->beginTransaction();try{$r=q('SELECT * FROM import_records WHERE id=? FOR UPDATE',[(int)$id])->fetch();if($r&&$r['pid']&&!importIdentityQuarantined($r['account_key'],$r['source_key'])){importApplyProfileToPatient((int)$r['pid'],$r,$actor);$n++;}$db->commit();}catch(Throwable $ex){if($db->inTransaction())$db->rollBack();throw $ex;}}return $n;}
function importMediaPaths():array{
 global $config;
 $root=$config['storage'].'/importer/media';
 $paths=['root'=>$root,'tmp'=>$root.'/tmp','staged'=>$root.'/staged','attached'=>$root.'/attached'];
 foreach($paths as $dir){if(!is_dir($dir)&&!mkdir($dir,0700,true)&&!is_dir($dir))throw new RuntimeException('import_media_directory');@chmod($dir,0700);}
 return $paths;
}
function importMediaTitle(array $m):string{
 $scope=(string)($m['source_scope']??'gallery');
 $code=trim((string)($m['appointment_code']??''));
 $date=trim((string)($m['source_date_jalali']??''));
 $title=$scope==='appointment'?'فایل نوبت':($scope==='documents'?'مدرک بقراط':'تصویر گالری بقراط');
 if($code!=='')$title.=' '.fa($code);
 if($date!=='')$title.=' · '.$date;
 return mb_substr($title,0,150);
}
function importAttachMediaToPatient(int $recordId,int $pid):array{
 global $db;
 if($recordId<=0||$pid<=0)return ['attached'=>0,'duplicates'=>0,'errors'=>0,'remaining'=>0];
 $record=q('SELECT pid,account_key,source_key FROM import_records WHERE id=?',[$recordId])->fetch();
 if(!$record||(int)$record['pid']!==$pid)throw new DomainException('رکورد انتقال به این پرونده متصل نیست.');
 if(importIdentityQuarantined($record['account_key'],$record['source_key']))return ['attached'=>0,'duplicates'=>0,'errors'=>0,'remaining'=>0];
 $paths=importMediaPaths();
 $rows=q("SELECT * FROM import_media WHERE record_id=? AND (document_id IS NULL OR status<>'attached') ORDER BY id",[$recordId])->fetchAll();
 $stats=['attached'=>0,'duplicates'=>0,'errors'=>0];
 foreach($rows as $m){
  $mediaId=(int)$m['id'];$storage=(string)$m['storage_name'];$sha=(string)$m['content_sha256'];
  if(!preg_match('/^[a-f0-9]{48}\.(?:jpg|png|webp|gif|tif|bmp|pdf)$/D',$storage)||!preg_match('/^[a-f0-9]{64}$/D',$sha)){
   q("UPDATE import_media SET status='error',error_code='invalid_media_metadata' WHERE id=?",[$mediaId]);$stats['errors']++;continue;
  }
  $db->beginTransaction();
  try{
   $existing=(int)(q('SELECT id FROM physio_patient_documents WHERE pid=? AND content_sha256=? LIMIT 1 FOR UPDATE',[$pid,$sha])->fetchColumn()?:0);
   if($existing){
    q("UPDATE import_media SET document_id=?,status='attached',error_code='' WHERE id=?",[$existing,$mediaId]);
    $shared=(int)q("SELECT COUNT(*) FROM import_media WHERE storage_name=? AND id<>? AND status IN ('stored','error')",[$storage,$mediaId])->fetchColumn();
    if($shared===0){$orphan=$paths['staged'].'/'.$storage;if(is_file($orphan))@unlink($orphan);}
    $db->commit();$stats['duplicates']++;continue;
   }
   $source=$paths['staged'].'/'.$storage;$target=$paths['attached'].'/'.$storage;
   if(!is_file($target)){
    if(!is_file($source))throw new RuntimeException('media_file_missing');
    if(!@rename($source,$target)){
     if(!@copy($source,$target))throw new RuntimeException('media_move_failed');
     @unlink($source);
    }
   }
   @chmod($target,0600);
   $jalali=trim((string)$m['source_date_jalali']);
   $gregorian=$jalali!==''?MasihaJalali::fromPersianDate($jalali):null;
   $createdAt=$gregorian&&$gregorian>='1970-01-02'&&$gregorian<='2038-01-18'?$gregorian.' 12:00:00':date('Y-m-d H:i:s');
   q('INSERT INTO physio_patient_documents(pid,title,storage_name,mime,bytes,created_at,storage_area,source_system,source_record_id,source_event_no,source_date_jalali,source_appointment_code,content_sha256) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)',[
    $pid,importMediaTitle($m),$storage,$m['mime'],(int)$m['bytes'],$createdAt,'boghrat-import','boghrat',$recordId,$m['event_no']!==null?(int)$m['event_no']:null,$jalali,(string)$m['appointment_code'],$sha
   ]);
   $documentId=(int)$db->lastInsertId();
   q("UPDATE import_media SET document_id=?,status='attached',error_code='' WHERE id=?",[$documentId,$mediaId]);
   $db->commit();$stats['attached']++;
  }catch(PDOException $ex){
   if($db->inTransaction())$db->rollBack();
   if((string)$ex->getCode()==='23000'){
    $existing=(int)(q('SELECT id FROM physio_patient_documents WHERE pid=? AND content_sha256=? LIMIT 1',[$pid,$sha])->fetchColumn()?:0);
    if($existing){q("UPDATE import_media SET document_id=?,status='attached',error_code='' WHERE id=?",[$existing,$mediaId]);$stats['duplicates']++;continue;}
   }
   q("UPDATE import_media SET status='error',error_code='document_insert_failed' WHERE id=?",[$mediaId]);$stats['errors']++;
  }catch(Throwable $ex){
   if($db->inTransaction())$db->rollBack();
   $code=$ex->getMessage()==='media_file_missing'?'media_file_missing':'attach_failed';
   q("UPDATE import_media SET status='error',error_code=? WHERE id=?",[$code,$mediaId]);$stats['errors']++;
  }
 }
 $stats['remaining']=(int)q("SELECT COUNT(*) FROM import_media WHERE record_id=? AND status<>'attached'",[$recordId])->fetchColumn();
 return $stats;
}
function importAction($a):bool{if(!str_starts_with($a,'import_'))return false;importNeed();global $db;
 if($a==='import_finance_retry'){importFinanceRetry();return true;}
 if($a==='import_identity_review'){importIdentityReviewAction();return true;}
 if($a==='import_settings'){$storageMb=num('storage_mb',0,2048);if($storageMb>0&&$storageMb<16)throw new DomainException('سقف آرشیو باید صفر یا بین ۱۶ تا ۲۰۴۸ مگابایت باشد.');$db->beginTransaction();q('SELECT id FROM import_connections WHERE id=1 FOR UPDATE');$c=importConfig();if(q("SELECT id FROM import_runs WHERE status='running' LIMIT 1")->fetchColumn())throw new DomainException('ابتدا انتقال را متوقف کنید و سپس تنظیمات را تغییر دهید.');$login=importUrl(val('login_url',255,true),'login');$source=importUrl(val('source_url',512,true),'source');$username=MasihaOtp::digits(val('username',100,true));$password=val('password',200);$cipher=$password!==''?importEncrypt($password):$c['password_cipher'];if($username!==$c['username']&&$password==='')$cipher=null;if(isset($_POST['forget_password']))$cipher=null;q('UPDATE import_connections SET login_url=?,source_url=?,username=?,password_cipher=?,hourly_limit=?,delay_seconds=?,total_limit=?,storage_mb=?,clinic_name=? WHERE id=1',[$login,$source,$username,$cipher,num('hourly_limit',0,2000),num('delay_seconds',1,120),num('total_limit',0,100000),$storageMb,val('clinic_name',160,true)]);$db->commit();audit('import_settings_updated');flash('تنظیمات ذخیره شد. رمز فعلی هیچ‌گاه نمایش داده نمی‌شود.');go('/imports');}
 if($a==='import_patient_settings'){if(q("SELECT id FROM import_runs WHERE status='running' LIMIT 1")->fetchColumn())throw new DomainException('برای تغییر شماره پرونده یا ثبت آرشیو، انتقال را موقتاً متوقف کنید.');$next=num('next_case_number',1,999999999999);importSetPatientNextNumber($next);$auto=isset($_POST['auto_register']);setsetting('import_auto_register',$auto?'1':'0');$stats=$auto?importRegisterPending((int)user()['id']):['created'=>0,'linked'=>0,'conflict'=>0,'remaining'=>(int)q('SELECT COUNT(*) FROM import_records WHERE pid IS NULL')->fetchColumn()];$backfilled=importBackfillLinkedPatients((int)user()['id']);audit('import_patient_settings');$msg='تنظیم شماره پرونده ذخیره شد. اطلاعات تکمیلی '.fa($backfilled).' پرونده متصل‌شده همگام شد.';if($auto)$msg.=' ایجاد جدید: '.fa($stats['created']).'، اتصال به پرونده موجود: '.fa($stats['linked']).'، نیازمند بررسی: '.fa($stats['conflict']).'.';if(($stats['remaining']??0)>0)$msg.=' باقی‌مانده بدون پرونده: '.fa($stats['remaining']).'.';flash($msg);go('/imports');}
 if($a==='import_start'||$a==='import_resume'){ $c=importConfig();if(!$c['username']||!$c['clinic_name'])throw new DomainException('نام کاربری و نام دقیق کلینیک را در تنظیمات ذخیره کنید.');if(!is_file('/opt/masiha-importer/ready'))throw new DomainException('موتور انتقال هنوز نصب نشده است.');$db->beginTransaction();q('SELECT id FROM import_connections WHERE id=1 FOR UPDATE');if(q("SELECT id FROM import_runs WHERE status='running' LIMIT 1")->fetchColumn())throw new DomainException('یک انتقال فعال وجود دارد.');$key=importAccount($c);
 if(!q("SELECT 1 FROM information_schema.TABLES WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='boghrat_source_id_runs'")->fetchColumn())throw new DomainException('جدول اجرای شناسه بقراط نصب نشده است.');
 if((int)$c['total_limit']!==300)throw new DomainException('در نسخه آزمایشی شناسه بقراط، سقف انتقال باید ۳۰۰ باشد.');
 if($a==='import_resume'){$id=num('run_id',1);$r=q('SELECT * FROM import_runs WHERE id=? FOR UPDATE',[$id])->fetch();if(!$r||$r['account_key']!==$key)throw new DomainException('حساب یا کلینیک تغییر کرده؛ یک انتقال جدید بسازید.');if(!q('SELECT 1 FROM boghrat_source_id_runs WHERE run_id=? AND target_count=300',[$id])->fetchColumn())throw new DomainException('این اجرای قدیمی است؛ انتقال جدید مبتنی بر شناسه بقراط را شروع کنید.');if($r['status']==='complete'){if(!q("SELECT 1 FROM information_schema.TABLES WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='import_checkpoints'")->fetchColumn()||!q("SELECT id FROM import_checkpoints WHERE run_id=? AND status='incomplete' LIMIT 1",[$id])->fetchColumn())throw new DomainException('این پیمایش کامل شده است؛ برای بازبینی فهرست، انتقال جدید بسازید.');q("UPDATE import_checkpoints SET revisited=0 WHERE run_id=? AND status='incomplete'",[$id]);}$retryCurrent=(bool)q('SELECT id FROM import_records WHERE run_id=? AND source_page=? AND source_row=? LIMIT 1',[$id,(int)$r['page_no'],(int)$r['row_no']])->fetchColumn();if((int)$c['total_limit']>0&&(int)$r['processed']>=(int)$c['total_limit']&&!$retryCurrent&&$r['status']!=='complete'&&!q("SELECT 1 FROM import_checkpoints WHERE run_id=? AND status='incomplete' AND counted=1 LIMIT 1",[$id])->fetchColumn())throw new DomainException('برای ادامه، سقف کل را بیشتر از تعداد پردازش‌شده تعیین کنید.');q("UPDATE import_runs SET status='running',not_before=NOW(),hourly_limit=?,delay_seconds=?,total_limit=?,storage_mb=?,message='ادامه از آخرین نقطه ثبت‌شده' WHERE id=?",[$c['hourly_limit'],$c['delay_seconds'],$c['total_limit'],$c['storage_mb'],$id]);}else{$startPage=num('start_page',1,10000);$displayRow=num('start_row',1,100000);$startRow=importStartRowIndex($startPage,$displayRow);if($startPage!==1||$startRow!==0)throw new DomainException('برای آزمون ۳۰۰ مراجعه، صفحه و ردیف شروع هر دو باید ۱ باشند.');q("INSERT INTO import_runs(account_key,status,page_no,row_no,hourly_limit,delay_seconds,total_limit,storage_mb,created_by,message) VALUES(?,'running',?,?,?,?,?,?,?,?)",[$key,$startPage,$startRow,$c['hourly_limit'],$c['delay_seconds'],$c['total_limit'],$c['storage_mb'],user()['id'],'در انتظار اجرای موتور شناسه یکتای بقراط']);$id=(int)$db->lastInsertId();q('INSERT INTO boghrat_source_id_runs(run_id,target_count) VALUES(?,300)',[$id]);}$db->commit();audit('import_requested',$id);flash('انتقال در صف قرار گرفت. موتور در کمتر از یک دقیقه وضعیت را بررسی می‌کند.');go('/imports');}
 if($a==='import_pause'){$id=num('run_id',1);q("UPDATE import_runs SET status='paused',message='توقف توسط مدیر؛ ذخیره رکورد جاری ممکن است تکمیل شود.' WHERE id=? AND status='running'",[$id]);audit('import_paused',$id);flash('توقف درخواست شد.');go('/imports');}
 if($a==='import_promote'){$id=num('record_id',1);$db->beginTransaction();$r=q('SELECT * FROM import_records WHERE id=? FOR UPDATE',[$id])->fetch();if(!$r)throw new DomainException('رکورد پیدا نشد.');if(importIdentityQuarantined($r['account_key'],$r['source_key']))throw new DomainException('هویت این بیمار در صف بررسی دستی است.');if($r['pid'])throw new DomainException('این رکورد قبلاً به پرونده متصل شده است.');$pid=num('pid');if($pid){if(!q('SELECT pid FROM patients WHERE pid=?',[$pid])->fetchColumn())throw new DomainException('شماره پرونده مسیحا پیدا نشد.');}else{$fname=val('fname',80,true);$lname=val('lname',100,true);$mobile=$r['mobile']!==''?MasihaOtp::mobile($r['mobile']):null;$national=preg_match('/^\d{10}$/D',$r['national_id'])?$r['national_id']:null;if(($mobile&&q('SELECT pid FROM patients WHERE phone_cell=?',[$mobile])->fetchColumn())||($national&&q('SELECT pid FROM patients WHERE national_id=?',[$national])->fetchColumn()))throw new DomainException('شماره همراه یا کد ملی در مسیحا وجود دارد؛ پس از بررسی، شماره پرونده موجود را برای اتصال وارد کنید.');q("INSERT INTO patients(fname,lname,phone_cell,national_id,address,notes,created_by) VALUES(?,?,?,?,'',?,?)",[$fname,$lname,$mobile,$national,'اطلاعات منبع در آرشیو انتقال بقراط، رکورد '.$id.' محفوظ است.',user()['id']]);$pid=(int)$db->lastInsertId();}q('UPDATE import_records SET pid=? WHERE id=?',[$pid,$id]);$db->commit();$mediaStats=importAttachMediaToPatient($id,$pid);audit('import_linked',$id);flash('رکورد به پرونده مسیحا متصل شد؛ تصاویر منتقل‌شده: '.fa($mediaStats['attached']).'، تکراری: '.fa($mediaStats['duplicates']).'، خطا: '.fa($mediaStats['errors']).'.');go('/imports?record='.$id);}
 return false;
}
function importsView():void{importNeed();$c=importConfig();$id=(int)($_GET['record']??0);layout('imports','انتقال اطلاعات از بقراط','دریافت اطلاعات قابل‌مشاهده، با محدودیت‌های قابل تنظیم، ذخیره محلی و امکان ادامه.');if($id){$r=q('SELECT * FROM import_records WHERE id=?',[$id])->fetch();if(!$r){emptyState('رکورد پیدا نشد','');endLayout();return;}$data=json_decode($r['payload'],true)?:[];$mediaRows=q('SELECT * FROM import_media WHERE record_id=? ORDER BY source_scope,event_no,id',[$id])->fetchAll();$scanRows=q('SELECT * FROM import_media_scans WHERE record_id=? ORDER BY scope_key',[$id])->fetchAll();echo '<section class="panel form-panel"><h2>'.e($r['display_name']).'</h2><p>صفحه '.fa($r['source_page']).' · ردیف '.fa(importGlobalRowNumber((int)$r['source_page'],(int)$r['source_row'])).' · '.jd($r['updated_at'],'yyyy/MM/dd HH:mm').'</p><p class="notice">نسخه منبع برای بررسی نگهداری شده است. مبالغ سوابق به حسابداری مسیحا منتقل نشده‌اند.</p>';foreach(['personal'=>'اطلاعات شخصی و فرم‌های نمایان','history'=>'سوابق ویزیت و پرداختِ قابل‌مشاهده'] as $k=>$title){echo '<h2>'.$title.'</h2><pre class="import-text">'.e($data[$k]??'دریافت نشده').'</pre>';}$summary=is_array($data['history_summary']??null)?$data['history_summary']:[];$events=$summary['events']??[];$financial=$summary['financial_lines']??[];if($events){echo '<h2>ویزیت‌ها و رویدادهای ساختاریافته</h2><div class="table-scroll"><table><thead><tr><th>تاریخ</th><th>ساعت</th><th>کد نوبت</th><th>درمانگر</th><th>وضعیت</th><th>خدمت</th><th>کالا</th></tr></thead><tbody>';foreach($events as $ev)echo '<tr><td>'.e($ev['date_jalali']??'').'</td><td>'.e($ev['time']??'').'</td><td>'.e($ev['appointment_code']??'').'</td><td>'.e($ev['practitioner']??'').'</td><td>'.e($ev['status']??'').'</td><td>'.e($ev['services']??'').'</td><td>'.e($ev['goods']??'').'</td></tr>';echo '</tbody></table></div>';}if($financial){echo '<h2>خطوط مالی قابل‌مشاهده</h2><ul>';foreach($financial as $line)echo '<li>'.e($line).'</li>';echo '</ul><p class="hint">این اطلاعات هنوز به حسابداری داخلی مسیحا ثبت نشده‌اند و فقط آرشیو منبع هستند.</p>';}$forms=$data['forms']??[];if(is_array($forms)&&$forms){echo '<h2>فرم‌های قابل‌مشاهده</h2>';foreach($forms as $name=>$text)echo '<details><summary>'.e($name).'</summary><pre class="import-text">'.e($text).'</pre></details>';}echo '<h2>لینک‌های نمایان در پرونده</h2><ul>';foreach(($data['links']??[]) as $l){$url=$l['url']??'';$u=parse_url($url);if(($u['scheme']??'')==='https'&&in_array($u['host']??'',['app.boghrat.com','account.boghrat.com']))echo '<li><a target="_blank" rel="noopener noreferrer" href="'.e($url).'">'.e($l['text']??$url).'</a></li>';}echo '</ul><p class="hint">وجود لینک به معنای دریافت محتوای مقصد نیست. وضعیت دریافت تصاویر و پیوست‌ها جداگانه ثبت می‌شود.</p>';if($scanRows||$mediaRows){echo '<h2>وضعیت تصاویر و پیوست‌ها</h2><p>تصاویر دریافت‌شده: '.fa(count($mediaRows)).'</p><div class="table-scroll"><table><thead><tr><th>مسیر</th><th>تاریخ</th><th>کد نوبت</th><th>وضعیت</th><th>فایل</th></tr></thead><tbody>';foreach($mediaRows as $m){$label=match($m['source_scope']){'gallery'=>'گالری عکس‌ها','documents'=>'مدارک پرونده',default=>'تصاویر نوبت'};$status=$m['status']==='attached'?'به پرونده متصل شده':($m['status']==='stored'?'در آرشیو امن؛ منتظر اتصال پرونده':'نیازمند بررسی');echo '<tr><td>'.e($label).'</td><td>'.e($m['source_date_jalali']?:'—').'</td><td>'.e($m['appointment_code']?:'—').'</td><td>'.e($status).'</td><td>'.($m['document_id']?'<a href="/document?id='.(int)$m['document_id'].'">مشاهده</a>':'—').'</td></tr>';}echo '</tbody></table></div>';if($scanRows){echo '<h3>پیمایش مسیرها</h3><ul>';foreach($scanRows as $scan){$label=match($scan['source_scope']){'gallery'=>'گالری عکس‌ها','documents'=>'مدارک پرونده',default=>'نوبت '.fa($scan['event_no']??0)};$state=$scan['status']==='complete'?'کامل':($scan['status']==='partial'?'ناقص':'نیازمند بررسی');echo '<li>'.e($label).' · '.e($state).' · یافت‌شده: '.fa($scan['found_count']).' · ذخیره‌شده: '.fa($scan['saved_count']).'</li>';}echo '</ul>';}}echo '</section><section class="panel form-panel">';if($r['pid'])echo '<a class="button primary" href="/patient?id='.(int)$r['pid'].'">پرونده مسیحا شماره '.fa($r['pid']).'</a>';else{sectiontitle('ایجاد یا اتصال پرونده پس از بررسی');formstart('import_promote');hidden('record_id',$id);field('pid','شماره پرونده موجود در مسیحا',0,'number','صفر: ایجاد پرونده جدید. عدد دیگر: اتصال این آرشیو به همان پرونده.',true,false,'min="0"');field('fname','نام','','text','برای ساخت پرونده جدید، نام را مطابق مدرک بیمار وارد کنید.');field('lname','نام خانوادگی','','text','برای ساخت پرونده جدید ضروری است.');formend('ثبت اتصال پرونده','/imports');}echo '</section>';endLayout();return;}
 $r=q('SELECT * FROM import_runs ORDER BY id DESC LIMIT 1')->fetch();$sum=q('SELECT COUNT(*) n,COALESCE(SUM(bytes),0)+(SELECT COALESCE(SUM(bytes),0) FROM import_versions)+(SELECT COALESCE(SUM(bytes),0) FROM import_media) bytes FROM import_records')->fetch();$mediaSummary=q("SELECT COUNT(*) total,COALESCE(SUM(bytes),0) bytes,SUM(status='attached') attached,SUM(status='stored') staged,SUM(status='error') errors FROM import_media")->fetch();echo '<div class="stats-grid three"><article class="stat-card"><span>رکوردهای آرشیو محلی</span><strong>'.fa($sum['n']).'</strong></article><article class="stat-card"><span>حجم آرشیو و تصاویر</span><strong>'.fa(number_format($sum['bytes']/1048576,2)).'<small> مگابایت</small></strong></article><article class="stat-card"><span>آخرین وضعیت</span><strong data-ui="large-number">'.e($r?importStatus($r['status']):'هنوز شروع نشده').'</strong></article></div><section class="panel form-panel"><h2>تصاویر و پیوست‌ها</h2><p>دریافت‌شده: <strong>'.fa($mediaSummary['total']??0).'</strong> · متصل به پرونده: <strong>'.fa($mediaSummary['attached']??0).'</strong> · در آرشیو امن: <strong>'.fa($mediaSummary['staged']??0).'</strong> · خطا: <strong>'.fa($mediaSummary['errors']??0).'</strong> · حجم: '.fa(number_format(((int)($mediaSummary['bytes']??0))/1048576,2)).' مگابایت</p></section>';
 if($r){echo '<section class="panel form-panel"><h2>انتقال شماره '.fa($r['id']).'</h2><p>'.e($r['message']).'</p><p>بررسی‌شده: '.fa($r['processed']).((int)$r['total_limit']===0?' (بدون سقف کل)':' از '.fa($r['total_limit'])).' · سرعت: '.((int)$r['hourly_limit']===0?'بدون سقف ساعتی، فاصله '.fa($r['delay_seconds']).' ثانیه':fa($r['hourly_limit']).' در ساعت').' · سقف آرشیو: '.((int)$r['storage_mb']===0?'بدون سقف':fa($r['storage_mb']).' مگابایت').' · جدید: '.fa($r['saved']).' · قبلاً موجود: '.fa($r['duplicates']).' · نقطه ادامه: صفحه '.fa($r['page_no']).'، ردیف '.fa(importGlobalRowNumber((int)$r['page_no'],(int)$r['row_no'])).'</p>';if($r['not_before'])echo '<p>اجرای بعدی از '.jd($r['not_before'],'yyyy/MM/dd HH:mm:ss').'</p>';formstart($r['status']==='running'?'import_pause':'import_resume');hidden('run_id',$r['id']);formend($r['status']==='running'?'توقف انتقال':'ادامه انتقال','/imports');echo '</section>';}
 if($r && q('SELECT 1 FROM boghrat_source_id_runs WHERE run_id=?',[$r['id']])->fetchColumn()){
  $live=(bool)q("SELECT 1 FROM information_schema.TABLES WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='boghrat_source_id_live_runs'")->fetchColumn() &&
    (bool)q('SELECT 1 FROM boghrat_source_id_live_runs WHERE run_id=?',[$r['id']])->fetchColumn();
  $liveJoin=$live?' JOIN boghrat_source_id_live_targets l ON l.run_id=t.run_id AND l.ordinal=t.ordinal ':'';
  $stats=q("SELECT COUNT(*) captured,COALESCE(SUM(k.status='complete' AND m.record_id IS NOT NULL AND p.record_id IS NOT NULL),0) completed,
    COALESCE(SUM(k.status='incomplete'),0) held FROM boghrat_source_id_targets t ".$liveJoin."
    LEFT JOIN import_checkpoints k ON k.run_id=t.run_id AND k.source_key=t.source_key
    LEFT JOIN boghrat_patient_source_ids m ON m.account_key=? AND m.boghrat_patient_id=t.source_id
    LEFT JOIN boghrat_timeline_patients p ON p.record_id=m.record_id AND p.pid=m.pid
    WHERE t.run_id=?",[$r['account_key'],$r['id']])->fetch();
  echo '<section class="panel form-panel"><h2>پیشرفت انتقال با شناسه بقراط</h2><p>شناسه‌های هدف فعال: '.fa($stats['captured']).' از '.fa($r['total_limit']).' · پرونده‌های کامل: '.fa($stats['completed']).' · صف بازبینی: '.fa($stats['held']).'</p>';
  $held=q("SELECT t.ordinal,k.error_code,".($live?'l.page_no,l.row_no':'k.page_no,k.row_no')." FROM boghrat_source_id_targets t ".$liveJoin." JOIN import_checkpoints k ON k.run_id=t.run_id AND k.source_key=t.source_key WHERE t.run_id=? AND k.status='incomplete' ORDER BY t.ordinal LIMIT 30",[$r['id']])->fetchAll();
  if($held){
   echo '<div class="table-scroll"><table><thead><tr><th>آخرین موقعیت مشاهده‌شده</th><th>علت بازبینی</th></tr></thead><tbody>';
   foreach($held as $h)echo '<tr><td>'.fa(importGlobalRowNumber((int)$h['page_no'],(int)$h['row_no'])).'</td><td>'.e($h['error_code']).'</td></tr>';
   echo '</tbody></table></div><p class="hint">حداکثر ۳۰ مورد نمایش داده شده است. موارد ناقص در ادامه انتقال دوباره بررسی می‌شوند؛ موارد مالی منتظر تصمیم مدیر می‌مانند.</p>';
  }
  echo '</section>';
 }
 // Legacy contact-based review is hidden in the ID-only importer; keep its historical data and internal safeguards.
 importFinanceReviewPanel(importAccount($c));
 importBrowserPanel();
 $nextCase=importPatientNextNumber();$autoRegister=importPatientAutoEnabled();$pendingPatients=(int)q('SELECT COUNT(*) FROM import_records WHERE pid IS NULL')->fetchColumn();echo '<section class="panel form-panel">';sectiontitle('ثبت خودکار پرونده بیماران','شماره پرونده برای بیماران دستی و مراجعین واردشده از یک توالی مشترک استفاده می‌کند.');echo '<p>شماره پرونده بعدی فعلی: <strong>'.fa($nextCase).'</strong> · آرشیو بدون پرونده: <strong>'.fa($pendingPatients).'</strong></p>';formstart('import_patient_settings');echo '<div class="form-grid">';field('next_case_number','شماره پرونده بعدی',$nextCase,'number','شماره انتخابی باید از همه شماره پرونده‌های موجود بزرگ‌تر باشد. پس از آن همه پرونده‌های جدید به‌ترتیب شماره می‌گیرند.',true,false,'min="1"');echo '</div>';check('auto_register','ثبت خودکار رکوردهای واکشی‌شده در پرونده بیماران',$autoRegister);echo '<p class="hint">با فعال‌کردن این گزینه، آرشیو قبلی نیز تا ۲۰۰۰ رکورد در هر بار ذخیره پردازش می‌شود. تطبیق با پرونده موجود ابتدا با کد ملی و سپس موبایل انجام می‌شود؛ تعارض‌ها برای بررسی دستی باقی می‌مانند.</p>';formend('ذخیره شماره و ثبت آرشیو فعلی','/imports');echo '</section>';
 echo '<section class="panel form-panel">';sectiontitle('تنظیمات اتصال و محدودیت‌ها','نام دقیق کلینیک برای جلوگیری از انتقال اطلاعات مجموعه اشتباه بررسی می‌شود.');formstart('import_settings');echo '<div class="form-grid">';field('login_url','لینک ورود به بقراط',$c['login_url'],'url','آدرس جدید: https://account.boghrat.com/auth/sso — موتور انتقال خودکار «ورود با رمز عبور» را انتخاب می‌کند؛ ورود پیامکی/رمز یک‌بارمصرف استفاده نمی‌شود.',true);field('source_url','لینک فهرست مراجعین',$c['source_url'],'url','آدرس پذیرش با شناسه کلینیک، مطابق صفحه‌ای که خودتان باز کرده‌اید.',true);field('username','نام کاربری',$c['username'],'text','نام کاربری یا شماره همراه حساب بقراط.',true,false,'autocomplete="off"');field('password','پسورد بقراط','','password',$c['password_cipher']?'رمز قبلاً ذخیره شده؛ برای حفظ آن خالی بگذارید.':'رمز فقط در سرور با رمزنگاری ذخیره می‌شود؛ در گزارش یا بسته نصب قرار نمی‌گیرد.',false,false,'autocomplete="new-password"');field('clinic_name','نام دقیق کلینیک در بقراط',$c['clinic_name'],'text','دقیقاً مانند انتخابگر کلینیک در بالای صفحه بقراط.',true);field('hourly_limit','تعداد استخراج در هر ساعت',$c['hourly_limit'],'number','از ۰ (بدون سقف ساعتی) تا ۲۰۰۰ استخراج در ساعت. فاصله بین واکشی‌ها جداگانه رعایت می‌شود.',true,false,'min="0" max="2000"');field('delay_seconds','فاصله بین واکشی‌ها (ثانیه)',$c['delay_seconds'],'number','حداقل فاصله ۱ ثانیه و حداکثر ۱۲۰ ثانیه است؛ سرعت واقعی به زمان پاسخ بقراط بستگی دارد.',true,false,'min="1" max="120"');field('total_limit','تعداد کل استخراج در این انتقال',$c['total_limit'],'number','سقف پرونده‌های بررسی‌شده، شامل رکوردهای تکراری؛ از ۰ (بدون سقف کل) تا ۱۰۰۰۰۰.',true,false,'min="0" max="100000"');field('storage_mb','سقف آرشیو و تصاویر (مگابایت)',$c['storage_mb'],'number','۰ (بدون سقف آرشیو) یا ۱۶ تا ۲۰۴۸ مگابایت؛ حداقل ۵۱۲ مگابایت فضای دیسک باید آزاد بماند.',true,false,'min="0" max="2048"');echo '</div>';check('forget_password','حذف رمز ذخیره‌شده',false);formend('ذخیره تنظیمات','/imports');echo '</section><section class="panel form-panel">';sectiontitle('شروع انتقال جدید با شناسه بقراط','نسخه آزمایشی: ۳۰۰ شناسه یکتای فعال. شناسه‌های هر صفحه هنگام رسیدن به آن ثبت می‌شوند؛ تغییر شماره ردیف باعث تکرار انتقال نمی‌شود.');echo '<p>اطلاعات دو تب، تصاویر گالری و تصاویر پیوست‌شده به نوبت‌ها به‌صورت تک‌به‌تک دریافت و با شناسه و تاریخ منبع آرشیو می‌شوند. فایل‌ها تا زمان اتصال بیمار در آرشیو خصوصی می‌مانند. تغییر ساختار صفحه یا پیام منع دسترسی، فرایند را متوقف می‌کند.</p>';echo '<p class="hint">برای ورود دستی یا تکمیل تأیید، از مرورگر روی همین صفحه استفاده کنید.</p>';formstart('import_start');field('start_page','صفحه شروع',1,'number','شماره صفحه فهرست بقراط که پرونده آزمایشی در آن قرار دارد؛ هر صفحه ۱۰ ردیف دارد.',true,false,'min="1" max="10000"');field('start_row','شماره ردیف نمایش‌داده‌شده در جدول',1,'number','شماره‌ای را وارد کنید که در ستون «ردیف» بقراط می‌بینید؛ صفحه ۲ شامل ردیف‌های ۱۱ تا ۲۰ است. برای ردیف ۱۹، مقدار ۱۹ را وارد کنید.',true,false,'min="1" max="100000"');formend('شروع انتقال ۳۰۰ مراجعه با شناسه بقراط','/imports');echo '</section><section class="panel form-panel"><h2>آرشیو دریافت‌شده</h2><form method="get" class="search-form"><input name="q" aria-label="جستجوی آرشیو" placeholder="نام، شماره همراه یا کد ملی" value="'.e($_GET['q']??'').'"><button class="button secondary">جستجو</button></form>';$search=mb_substr(trim((string)($_GET['q']??'')),0,100);$page=max(1,(int)($_GET['p']??1));$where=$search!==''?'WHERE display_name LIKE ? OR mobile LIKE ? OR national_id LIKE ?':'';$args=$search!==''?array_fill(0,3,'%'.$search.'%'):[];$rows=q('SELECT ir.id,ir.display_name,ir.confidence,ir.completeness,ir.pid,ir.updated_at,
 EXISTS(SELECT 1 FROM boghrat_timeline_patients t WHERE t.record_id=ir.id AND t.pid=ir.pid) AS native_verified,
 EXISTS(SELECT 1 FROM import_finance_reviews f WHERE f.record_id=ir.id AND f.status IN (\'pending\',\'retry_requested\')) AS finance_pending,
 EXISTS(SELECT 1 FROM import_checkpoints k JOIN import_runs rr ON rr.id=k.run_id WHERE k.source_key=ir.source_key AND rr.account_key=ir.account_key AND k.run_id=(SELECT MAX(id) FROM import_runs WHERE account_key=ir.account_key) AND k.status IN (\'pending\',\'incomplete\') AND k.error_code=\'form_reader_reaudit\') AS audit_pending
 FROM import_records ir '.$where.' ORDER BY id DESC LIMIT 30 OFFSET '.(($page-1)*30),$args)->fetchAll();echo '<div class="table-scroll"><table><thead><tr><th>مراجعه</th><th>وضعیت</th><th>پرونده مسیحا</th><th></th></tr></thead><tbody>';foreach($rows as $x)echo '<tr><td>'.e($x['display_name']).'</td><td>'.(!empty($x['finance_pending'])?'دریافت اطلاعات؛ مغایرت مالی نیازمند بررسی':(!empty($x['audit_pending'])?'در صف بازبینی فرم‌ها':(!empty($x['native_verified'])?'انتقال ساختاریافته تأیید شده':($x['completeness']==='tabs_saved'?'دو تب دریافت شد؛ بررسی منبع لازم است':'دریافت ناقص / نیازمند بررسی')))).'</td><td>'.($x['pid']?fa($x['pid']):'هنوز متصل نشده').'</td><td><a class="text-link" href="?record='.$x['id'].'">بررسی اطلاعات</a></td></tr>';echo '</tbody></table></div><div class="pagination">';if($page>1)echo '<a href="?p='.($page-1).'&q='.urlencode($search).'">قبلی</a>';if(count($rows)===30)echo '<a href="?p='.($page+1).'&q='.urlencode($search).'">بعدی</a>';echo '</div></section>';endLayout();}

function importBrowserPanel():void{?>
<link rel="stylesheet" href="/assets/import-browser.css">
<section class="panel form-panel" id="import-browser">
 <h2>مرورگر ورود به بقراط</h2>
 <p>در مرورگر زیر وارد بقراط شوید یا تأیید ورود را تکمیل کنید. سپس در صورت نیاز انتقال را دستی ادامه دهید.</p>
 <button type="button" class="button secondary" data-connect>اتصال به مرورگر</button>
 <button type="button" class="button secondary" data-fullscreen disabled>تمام‌صفحه</button>
 <p role="status">قطع شده</p>
 <div class="import-browser-screen" hidden></div>
</section>
<script type="module" src="/assets/import-browser.js"></script>
<?php }
