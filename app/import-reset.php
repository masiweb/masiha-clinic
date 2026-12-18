<?php
// The reset is an explicit admin action, never invoked by a transfer or a GET.
function importResetCount(string $account):int{
 return (int)q('SELECT COUNT(*) FROM import_records WHERE account_key=?',[$account])->fetchColumn();
}
function importResetView():void{
 importNeed();$account=importAccount(importConfig());$n=importResetCount($account);
 layout('imports','حذف داده‌های واکشی‌شده','فقط داده‌های انتقال حساب فعلی بقراط.');
 echo '<section class="panel form-panel"><h2>تأیید حذف داده‌های انتقال</h2><p>تعداد رکوردهای واکشی‌شده: <strong>'.fa($n).'</strong></p><p>پرونده‌های واردشده، سوابق، نوبت‌ها، پرداخت‌ها، تصاویر و نقاط کنترل این حساب حذف می‌شوند. نسخه پشتیبان خصوصی قبل از حذف ایجاد می‌شود. در صورت وجود داده دستی یا مالکیت نامشخص، عملیات متوقف خواهد شد.</p>';
 if(q("SELECT 1 FROM import_runs WHERE status='running' LIMIT 1")->fetchColumn())echo '<p>ابتدا انتقال را متوقف کنید.</p>';
 else{
  formstart('import_reset_data');hidden('expected_records',$n);
  field('confirm_reset','برای تأیید عبارت «حذف داده‌ها» را وارد کنید','','text','این عملیات از داخل پنل قابل بازگشت نیست.',true);
  echo '<div class="form-actions"><button class="button danger" type="submit">حذف داده‌های واکشی‌شده</button><a class="button secondary" href="/imports">انصراف</a></div></form>';
 }
 echo '</section>';endLayout();
}
function importResetScope(string $account):array{
 global $db;
 // Only native, independently identified records. Do not guess about legacy/manual ownership.
 $ids=['rr'=>'SELECT id FROM import_runs WHERE account_key=?','rec'=>'SELECT id FROM import_records WHERE account_key=?','pat'=>'SELECT DISTINCT pid AS id FROM import_records WHERE account_key=? AND pid IS NOT NULL'];
 foreach($ids as $key=>$sql){
  q("CREATE TEMPORARY TABLE reset_$key (id BIGINT UNSIGNED PRIMARY KEY) ENGINE=InnoDB");
  q("INSERT INTO reset_$key ".$sql,[$account]);
 }
 foreach(['ep'=>'SELECT id FROM physio_episodes WHERE pid IN (SELECT id FROM reset_pat)','sess'=>'SELECT id FROM physio_sessions WHERE episode_id IN (SELECT id FROM reset_ep)','pay'=>'SELECT id FROM physio_payments WHERE episode_id IN (SELECT id FROM reset_ep)','doc'=>'SELECT id FROM physio_patient_documents WHERE pid IN (SELECT id FROM reset_pat)','form'=>'SELECT id FROM clinic_form_submissions WHERE pid IN (SELECT id FROM reset_pat)'] as $key=>$sql){
  q("CREATE TEMPORARY TABLE reset_$key (id BIGINT UNSIGNED PRIMARY KEY) ENGINE=InnoDB");q("INSERT INTO reset_$key ".$sql);
 }
 q('SELECT pid FROM patients WHERE pid IN (SELECT id FROM reset_pat) FOR UPDATE')->fetchAll();
 $checks=[
 "SELECT 1 FROM import_records r LEFT JOIN patients p ON p.pid=r.pid LEFT JOIN boghrat_patient_source_ids m ON m.record_id=r.id AND m.pid=r.pid AND m.account_key=r.account_key WHERE r.account_key=? AND (r.pid IS NULL OR p.pid IS NULL OR r.completeness<>'native' OR m.record_id IS NULL OR (p.created_at<>r.created_at AND NOT EXISTS(SELECT 1 FROM audit a WHERE a.entity=p.pid AND a.action='import_patient_created_native' AND a.created_at>=p.created_at))) LIMIT 1"=>[$account],
 "SELECT 1 FROM import_records WHERE pid IN (SELECT id FROM reset_pat) AND account_key<>? LIMIT 1"=>[$account],
 "SELECT 1 FROM audit a JOIN patients p ON p.pid=a.entity WHERE p.pid IN (SELECT id FROM reset_pat) AND a.created_at>=p.created_at AND a.action IN ('patient_saved','patient_archived','patient_photo_updated','import_patient_linked') LIMIT 1"=>[],
 "SELECT 1 FROM physio_sessions s WHERE s.id IN (SELECT id FROM reset_sess) AND NOT EXISTS(SELECT 1 FROM boghrat_appointment_identity a WHERE a.session_id=s.id AND a.account_key=?) LIMIT 1"=>[$account],
 "SELECT 1 FROM physio_payments p WHERE p.id IN (SELECT id FROM reset_pay) AND NOT EXISTS(SELECT 1 FROM boghrat_native_payments n JOIN import_records r ON r.id=n.record_id WHERE n.payment_id=p.id AND r.account_key=?) LIMIT 1"=>[$account],
 "SELECT 1 FROM physio_patient_documents WHERE id IN (SELECT id FROM reset_doc) AND (COALESCE(source_system,'')<>'boghrat' OR storage_area<>'boghrat-import') LIMIT 1"=>[],
 "SELECT 1 FROM clinic_form_submissions WHERE id IN (SELECT id FROM reset_form) AND source_system<>'boghrat' LIMIT 1"=>[],
 "SELECT 1 FROM patient_account_ledger WHERE pid IN (SELECT id FROM reset_pat) AND source_system<>'boghrat' LIMIT 1"=>[],
 "SELECT 1 FROM inventory_movements WHERE pid IN (SELECT id FROM reset_pat) AND (movement_type<>'historical_usage' OR affects_stock<>0) LIMIT 1"=>[],
 // Imported media are part of the reset plan, not a reason to block it.
 // Verify that attached media point to a document owned by the same patient.
 "SELECT 1 FROM import_media m JOIN import_records r ON r.id=m.record_id LEFT JOIN physio_patient_documents d ON d.id=m.document_id WHERE m.record_id IN (SELECT id FROM reset_rec) AND (m.status<>'attached' OR d.id IS NULL OR d.pid<>r.pid OR COALESCE(d.source_system,'')<>'boghrat' OR d.storage_area<>'boghrat-import' OR d.content_sha256 IS NULL OR BINARY d.content_sha256<>BINARY m.content_sha256 OR d.bytes<>m.bytes) LIMIT 1"=>[],
 "SELECT 1 FROM import_media m WHERE m.record_id NOT IN (SELECT id FROM reset_rec) AND (m.document_id IN (SELECT id FROM reset_doc) OR BINARY m.storage_name IN (SELECT BINARY d.storage_name FROM physio_patient_documents d WHERE d.id IN (SELECT id FROM reset_doc))) LIMIT 1"=>[],
 "SELECT 1 FROM physio_patient_documents d WHERE d.id IN (SELECT id FROM reset_doc) AND (d.source_record_id IS NULL OR d.source_record_id NOT IN (SELECT id FROM reset_rec)) LIMIT 1"=>[],
 "SELECT 1 FROM clinic_forms WHERE pid IN (SELECT id FROM reset_pat) LIMIT 1"=>[],
 "SELECT 1 FROM sms_outbox WHERE pid IN (SELECT id FROM reset_pat) OR session_id IN (SELECT id FROM reset_sess) LIMIT 1"=>[],
 "SELECT 1 FROM boghrat_patient_source_ids WHERE pid IN (SELECT id FROM reset_pat) AND account_key<>? LIMIT 1"=>[$account],
 "SELECT 1 FROM physio_session_documents WHERE session_id IN (SELECT id FROM reset_sess) AND document_id NOT IN (SELECT id FROM reset_doc) LIMIT 1"=>[],
 "SELECT 1 FROM visit_history_reviews WHERE pid IN (SELECT id FROM reset_pat) LIMIT 1"=>[],
 "SELECT 1 FROM visit_events WHERE session_id IN (SELECT id FROM reset_sess) LIMIT 1"=>[],
 "SELECT 1 FROM visit_workflows WHERE session_id IN (SELECT id FROM reset_sess) LIMIT 1"=>[],
 "SELECT 1 FROM financial_changes WHERE payment_id IN (SELECT id FROM reset_pay) LIMIT 1"=>[],
 "SELECT 1 FROM physio_session_documents WHERE document_id IN (SELECT id FROM reset_doc) AND session_id NOT IN (SELECT id FROM reset_sess) LIMIT 1"=>[],
 ];
 foreach($checks as $sql=>$args)if(q($sql,$args)->fetchColumn())throw new DomainException('داده دستی، قدیمی یا مالکیت نامشخص شناسایی شد؛ حذف خودکار انجام نشد.');
 $plan=[];
 $add=function(string $tables,string $col,string $scope)use(&$plan){foreach(explode(' ',$tables) as $table)$plan[$table]=["$col IN (SELECT id FROM reset_$scope)",[]];};
 $add('boghrat_source_id_live_targets boghrat_source_id_live_runs boghrat_source_id_targets boghrat_source_id_runs import_checkpoints import_events','run_id','rr');
 $add('boghrat_document_occurrences boghrat_appointment_identity boghrat_native_payments boghrat_patient_source_ids boghrat_timeline_patients import_finance_reviews import_event_goods import_event_payments import_event_services import_financial_allocations import_financial_lines import_financial_summary import_financial_transactions import_media_scans import_media import_patient_events import_patient_form_fields import_patient_profiles import_versions','record_id','rec');
 foreach(['import_finance_reviews','import_identity_reviews','import_identity_observations','import_quota'] as $t)$plan[$t]=['account_key=?',[$account]];
 // This archive was introduced only in some schema versions.
 if(q("SELECT 1 FROM information_schema.TABLES WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='import_identity_review_recheck_archive'")->fetchColumn())
  $plan['import_identity_review_recheck_archive']=['account_key=?',[$account]];
 $add('clinic_form_submission_values','submission_id','form');$add('clinic_form_submissions','id','form');
 $add('document_events','document_id','doc');$add('physio_session_documents','session_id','sess');
 $add('financial_changes','payment_id','pay');$add('patient_account_ledger inventory_movements','pid','pat');
 $add('session_diagnoses session_hashtags session_labels session_label_modes session_packages session_treatment_plans session_treatment_programs physio_session_services visit_events visit_workflows','session_id','sess');
 $add('visit_history_links visit_history_reviews','pid','pat');
 $add('referral_fees episode_billing','episode_id','ep');
 $add('physio_payments','id','pay');$add('physio_sessions','id','sess');$add('physio_episodes','id','ep');
 $add('patient_label_modes patient_profile_photos patient_therapists masiha_otp_challenges','pid','pat');
 $add('physio_patient_documents','id','doc');$add('import_records','id','rec');$add('import_runs','id','rr');$add('patients','pid','pat');
 return $plan;
}
function importResetApply():never{
 importNeed();global $db,$config;
 if(val('confirm_reset',30,true)!=='حذف داده‌ها')throw new DomainException('عبارت تأیید درست نیست.');
 $expected=num('expected_records',0,100000);$account=importAccount(importConfig());
 $lock=fopen($config['storage'].'/importer/worker.lock','c');
 if(!$lock||!flock($lock,LOCK_EX|LOCK_NB))throw new DomainException('موتور هنوز مشغول است؛ پس از توقف کامل دوباره اقدام کنید.');
 $backup=null;$files=[];
 try{
  // Complete the explicitly authorized reset even if the client disconnects.
  set_time_limit(540);ignore_user_abort(true);
  $db->beginTransaction();q('SELECT id FROM import_connections WHERE id=1 FOR UPDATE');
  if($account!==importAccount(importConfig())||q("SELECT 1 FROM import_runs WHERE status='running' LIMIT 1")->fetchColumn())throw new DomainException('حساب یا وضعیت انتقال تغییر کرده؛ دوباره بررسی کنید.');
  if(importResetCount($account)!==$expected)throw new DomainException('تعداد رکوردها تغییر کرده است؛ صفحه تأیید را دوباره باز کنید.');
  $plan=importResetScope($account);
  $base=$config['storage'].'/import-reset-backups';if(!is_dir($base)&&!mkdir($base,0700))throw new RuntimeException('reset_backup_dir');
  $backup=$base.'/'.gmdate('Ymd-His').'-'.bin2hex(random_bytes(8));if(!mkdir($backup,0700))throw new RuntimeException('reset_backup_dir');
  $manifest=[];
  foreach($plan as $table=>[$where,$args]){
   $f=fopen("$backup/$table.jsonl",'xb');if(!$f)throw new RuntimeException('reset_backup_file');chmod("$backup/$table.jsonl",0600);
   $count=0;$st=q("SELECT * FROM $table WHERE $where FOR UPDATE",$args);
   try{while($row=$st->fetch(PDO::FETCH_ASSOC)){
    $line=json_encode($row,JSON_UNESCAPED_UNICODE|JSON_THROW_ON_ERROR)."\n";
    if(fwrite($f,$line)!==strlen($line))throw new RuntimeException('reset_backup_write');
    $count++;
    if(in_array($table,['patient_profile_photos','physio_patient_documents'],true)){
     $name=$row['storage_name'];if($name!==basename($name)||$name==='')throw new RuntimeException('reset_file_name');
     $dir=$table==='patient_profile_photos'?'patient-photos':'importer/media/attached';
     $src=$config['storage'].'/'.$dir.'/'.$name;
     if(!is_file($src)||is_link($src))throw new RuntimeException('reset_file_missing');
     if($table==='physio_patient_documents' && !empty($row['content_sha256']) &&
        !hash_equals((string)$row['content_sha256'],(string)hash_file('sha256',$src)))throw new RuntimeException('reset_file_hash_mismatch');

     $dest=$backup.'/'.$table.'-'.$name;
     if(!copy($src,$dest)||hash_file('sha256',$src)!==hash_file('sha256',$dest))throw new RuntimeException('reset_file_backup');
     chmod($dest,0600);$files[]=$src;$manifest['files'][$table.'-'.$name]=hash_file('sha256',$dest);
    }
   }}finally{fclose($f);}
   $manifest['tables'][$table]=['rows'=>$count,'sha256'=>hash_file('sha256',"$backup/$table.jsonl")];
  }
  $json=json_encode($manifest,JSON_THROW_ON_ERROR|JSON_PRETTY_PRINT);
  if(file_put_contents("$backup/manifest.json",$json)!==strlen($json))throw new RuntimeException('reset_manifest');chmod("$backup/manifest.json",0600);
  foreach($plan as $table=>[$where,$args]){
   $n=q("DELETE FROM $table WHERE $where",$args)->rowCount();
   if($n!==$manifest['tables'][$table]['rows'])throw new RuntimeException('reset_count_mismatch');
  }
  if(importResetCount($account)!==0)throw new RuntimeException('reset_incomplete');
  audit('import_data_reset',$expected);$db->commit();
  // The private backup retains the originals. Unlink only exact files backed up above.
  $left=0;foreach(array_unique($files) as $file)if(is_file($file)&&!@unlink($file))$left++;
  flash('پاک‌سازی داده‌های انتقال انجام شد. بکاپ خصوصی ایجاد شد.'.($left?' تعدادی فایل بدون ارجاع در فضای خصوصی باقی مانده‌اند.':''));
 }catch(Throwable $ex){if($db->inTransaction())$db->rollBack();error_log('Masiha import reset failed: '.get_class($ex).' '.$ex->getMessage());throw $ex;}
 finally{flock($lock,LOCK_UN);fclose($lock);}
 go('/imports');
}
