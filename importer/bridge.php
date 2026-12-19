<?php
// Local stdin/stdout IPC only. Never place under public/ or invoke config in logs.
if(PHP_SAPI!=='cli')exit(1);
require __DIR__.'/../app/bootstrap.php';require __DIR__.'/../app/import.php';
function response($v):never{echo json_encode($v,JSON_UNESCAPED_UNICODE|JSON_THROW_ON_ERROR);exit;}
function importCheckpointSchema():void{
 if(q("SELECT 1 FROM information_schema.TABLES WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='import_checkpoints'")->fetchColumn())return;
 q("CREATE TABLE IF NOT EXISTS import_checkpoints (
  id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  run_id BIGINT UNSIGNED NOT NULL,
  source_key CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  page_no INT UNSIGNED NOT NULL,
  row_no INT UNSIGNED NOT NULL,
  status ENUM('pending','incomplete','complete') NOT NULL DEFAULT 'pending',
  counted TINYINT NOT NULL DEFAULT 0,
  revisited TINYINT NOT NULL DEFAULT 0,
  error_code VARCHAR(80) NOT NULL DEFAULT '',
  UNIQUE KEY (run_id,source_key),
  KEY (run_id,status,revisited,id)
 ) ENGINE=InnoDB");
}
function importSourceDate(?string $value):?string{
 $value=trim((string)$value);if($value==='')return null;
 $date=preg_split('/\s+/',$value,2)[0]??'';
 return MasihaJalali::fromPersianDate($date);
}
function importSourceDateTime(?string $value):?string{
 $value=trim((string)$value);if(!preg_match('/^(1[2345]\d{2}\/\d{1,2}\/\d{1,2})\s+([0-2]?\d):([0-5]?\d)$/',$value,$m))return null;
 $date=MasihaJalali::fromPersianDate($m[1]);if(!$date)return null;
 return $date.' '.sprintf('%02d:%02d:00',(int)$m[2],(int)$m[3]);
}
function importSourceKey(string $value):string{
 $value=str_replace(['ي','ك','‌'],['ی','ک',' '],trim($value));
 $value=mb_strtolower(preg_replace('/\s+/u',' ',$value));
 return hash('sha256',$value);
}
function importCatalogId(string $table,string $name):int{
 $name=mb_substr(trim($name),0,255);if($name==='')return 0;
 q("INSERT INTO $table(source_name,normalized_key) VALUES(?,?) ON DUPLICATE KEY UPDATE normalized_key=VALUES(normalized_key),last_seen=CURRENT_TIMESTAMP",[$name,importSourceKey($name)]);
 return (int)q("SELECT id FROM $table WHERE source_name=?",[$name])->fetchColumn();
}
function importServiceMapping(int $sourceId,string $name,?int $price,?string $observedDate=null):int{
 $mapped=(int)q('SELECT service_id FROM import_source_service_map WHERE source_service_id=?',[$sourceId])->fetchColumn();
 if($mapped)return $mapped;
 $category=(int)q("SELECT id FROM service_categories WHERE name='بقراط - واردشده' AND deleted=0 ORDER BY id LIMIT 1")->fetchColumn();
 if(!$category){q("INSERT INTO service_categories(name,active,deleted) VALUES('بقراط - واردشده',1,0)");$category=(int)$GLOBALS['db']->lastInsertId();}
 $service=(int)q('SELECT id FROM services WHERE name=? AND deleted=0 ORDER BY id LIMIT 1',[$name])->fetchColumn();
 if(!$service){q('INSERT INTO services(name,price,duration,active,category_id,deleted) VALUES(?,?,?,?,?,0)',[$name,max(0,(int)($price??0)),30,1,$category]);$service=(int)$GLOBALS['db']->lastInsertId();}
 q("INSERT INTO import_source_service_map(source_service_id,service_id,mapping_mode) VALUES(?,?,'auto') ON DUPLICATE KEY UPDATE service_id=VALUES(service_id)",[$sourceId,$service]);
 if($price!==null&&!q("SELECT id FROM service_tariffs WHERE service_id=? AND deleted=0 LIMIT 1",[$service])->fetchColumn()){
  $from=$observedDate&&preg_match('/^\d{4}-\d{2}-\d{2}$/D',$observedDate)?$observedDate:date('Y-m-d');
  q("INSERT INTO service_tariffs(service_id,tariff_type,title,contract_name,price_toman,effective_from,effective_to,active,source_system,created_by) VALUES(?,'normal','تعرفه پایه انتقال از بقراط','',?,?,NULL,1,'boghrat',0)",[$service,max(0,$price),$from]);
 }
 return $service;
}
function importInventoryItem(int $sourceId,string $name,?int $total,?float $quantity):int{
 $item=(int)q('SELECT id FROM inventory_items WHERE source_good_id=?',[$sourceId])->fetchColumn();
 if($item)return $item;
 $price=0;if($total!==null&&$quantity!==null&&$quantity>0)$price=(int)round($total/$quantity);
 q("INSERT INTO inventory_items(name,unit,sale_price_toman,active,source_good_id) VALUES(?,'عدد',?,1,?) ON DUPLICATE KEY UPDATE source_good_id=COALESCE(source_good_id,VALUES(source_good_id))",[$name,max(0,$price),$sourceId]);
 return (int)q('SELECT id FROM inventory_items WHERE source_good_id=? OR name=? ORDER BY source_good_id=? DESC,id LIMIT 1',[$sourceId,$name,$sourceId])->fetchColumn();
}
function importPractitionerMapping(string $name):array{
 $name=mb_substr(trim($name),0,255);if($name==='')return [0,0];
 $sourceId=importCatalogId('import_source_practitioners',$name);
 $staffId=(int)q('SELECT staff_id FROM import_source_practitioner_map WHERE source_practitioner_id=?',[$sourceId])->fetchColumn();
 if($staffId)return [$sourceId,$staffId];
 $staffId=(int)q("SELECT id FROM staff WHERE name=? AND role='therapist' AND deleted=0 ORDER BY active DESC,id LIMIT 1",[$name])->fetchColumn();
 if(!$staffId){
  $username='boghrat_'.substr(importSourceKey($name),0,16);
  $password=password_hash(bin2hex(random_bytes(32)),PASSWORD_DEFAULT);
  q("INSERT INTO staff(username,name,password_hash,role,active,deleted) VALUES(?,?,?,'therapist',0,0)",[$username,$name,$password]);
  $staffId=(int)$GLOBALS['db']->lastInsertId();
  q('INSERT IGNORE INTO staff_permissions(staff_id,permissions) VALUES(?,?)',[$staffId,json_encode(defaultsFor(''),JSON_UNESCAPED_UNICODE|JSON_THROW_ON_ERROR)]);
 }
 q("INSERT INTO import_source_practitioner_map(source_practitioner_id,staff_id,mapping_mode) VALUES(?,?,'auto') ON DUPLICATE KEY UPDATE staff_id=VALUES(staff_id)",[$sourceId,$staffId]);
 return [$sourceId,$staffId];
}
function importStatusCode(string $value):string{return match(trim($value)){'ویزیت شده'=>'done','غایب در مطب'=>'absent','کنسل شده'=>'cancelled',default=>'unknown'};}
function importModeCode(string $value):string{return match(trim($value)){'حضوری'=>'in_person','آنلاین'=>'online','تلفنی'=>'phone','تصویری'=>'video',default=>'unknown'};}
function importRegistrationCode(string $value):string{return match(trim($value)){'توسط مطب'=>'clinic','توسط بیمار'=>'patient','آنلاین'=>'online',default=>'unknown'};}
function importReasonCode(string $value):string{return match(trim($value)){'ویزیت'=>'visit','حضوری'=>'in_person','نرمال'=>'normal','ویزیت درمان'=>'treatment_visit','بیمار جدید'=>'new_patient','تمرین پلاس'=>'exercise_plus','ورزش درمانی'=>'exercise_therapy',default=>'other'};}
function importFormTemplateId(string $name):int{
 $name=mb_substr(trim($name),0,160);if($name==='')$name='فرم واردشده';
 q("INSERT INTO clinic_form_templates(title,kind,source_system,source_name,active) VALUES(?,'general','boghrat',?,1) ON DUPLICATE KEY UPDATE title=VALUES(title),active=1",[$name,$name]);
 return (int)q("SELECT id FROM clinic_form_templates WHERE source_system='boghrat' AND source_name=?",[$name])->fetchColumn();
}
function importSyncStructuredForms(int $recordId,int $pid):void{
 if($pid<=0)return;
 q("DELETE v FROM clinic_form_submission_values v JOIN clinic_form_submissions s ON s.id=v.submission_id WHERE s.source_system='boghrat' AND s.source_record_id=?",[$recordId]);
 q("DELETE FROM clinic_form_submissions WHERE source_system='boghrat' AND source_record_id=?",[$recordId]);
 $rows=q('SELECT * FROM import_patient_form_fields WHERE record_id=? ORDER BY form_no,sort_order,field_no',[$recordId])->fetchAll();
 $groups=[];foreach($rows as $row)$groups[(int)$row['form_no']][]=$row;
 foreach($groups as $items){
  if(!$items)continue;$formName=(string)$items[0]['form_name'];$templateId=importFormTemplateId($formName);$submitted='';
  foreach($items as $row)if((int)$row['is_meta']===1&&$row['field_name']==='تاریخ ثبت فرم'){$submitted=(string)$row['field_value'];break;}
  q("INSERT INTO clinic_form_submissions(template_id,pid,source_system,source_record_id,source_submitted_jalali,source_submitted_date,created_by) VALUES(?,?,'boghrat',?,?,?,0)",[$templateId,$pid,$recordId,mb_substr($submitted,0,20),importSourceDate($submitted)]);
  $submissionId=(int)$GLOBALS['db']->lastInsertId();
  foreach($items as $row){
   if((int)$row['is_meta']===1)continue;
   $label=mb_substr(trim((string)$row['field_name']),0,160);if($label==='')continue;
   $key=importSourceKey($label);$type=in_array($row['field_type'],['text','date','number','textarea','select','checkbox'],true)?$row['field_type']:'text';
   q("INSERT INTO clinic_form_template_fields(template_id,field_key,label,field_type,sort_order,required,source_field_name) VALUES(?,?,?,?,?,0,?) ON DUPLICATE KEY UPDATE label=VALUES(label),field_type=VALUES(field_type),sort_order=LEAST(sort_order,VALUES(sort_order)),source_field_name=VALUES(source_field_name)",[$templateId,$key,$label,$type,(int)$row['sort_order'],$label]);
   $fieldId=(int)q('SELECT id FROM clinic_form_template_fields WHERE template_id=? AND field_key=?',[$templateId,$key])->fetchColumn();
   q('INSERT INTO clinic_form_submission_values(submission_id,field_id,value_text) VALUES(?,?,?)',[$submissionId,$fieldId,(string)$row['field_value']]);
  }
 }
}
function importSyncOpeningLedger(int $pid):void{
 if(q("SELECT id FROM patient_account_ledger WHERE pid=? AND voided=0 AND entry_type<>'opening_balance' LIMIT 1",[$pid])->fetchColumn())return;
 $row=q("SELECT r.id,r.updated_at,f.outstanding_toman,f.credit_balance_toman
   FROM import_records r
   LEFT JOIN import_financial_summary f ON f.record_id=r.id
   WHERE r.pid=?
   ORDER BY r.updated_at DESC,r.id DESC LIMIT 1",[$pid])->fetch();
 if(!$row)return;
 $debt=max(0,(int)($row['outstanding_toman']??0));$credit=max(0,(int)($row['credit_balance_toman']??0));
 $date=substr((string)$row['updated_at'],0,10);if(!preg_match('/^\d{4}-\d{2}-\d{2}$/D',$date))$date=date('Y-m-d');
 q("INSERT INTO patient_account_ledger(pid,entry_date,entry_type,debit_toman,credit_toman,reference,source_system,source_record_id,entry_key,created_by,voided)
    VALUES(? ,? ,'opening_balance',?,?, 'مانده افتتاحیه انتقال‌یافته از بقراط','boghrat',?,CONCAT('boghrat-opening:',?),0,0)
    ON DUPLICATE KEY UPDATE entry_date=VALUES(entry_date),debit_toman=VALUES(debit_toman),credit_toman=VALUES(credit_toman),source_record_id=VALUES(source_record_id),reference=VALUES(reference),voided=0",
   [$pid,$date,$debt,$credit,(int)$row['id'],$pid]);
}
function mergeImportExtraction(array $record,array $old):array{
  $statuses=$record['section_status'];
  if(($statuses['history']??'')!=='complete'){
   foreach(['history','history_summary'] as $field){
    if(!empty($old[$field]))$record[$field]=$old[$field];
    elseif(($statuses['history']??'')!=='empty')unset($record[$field]);
   }
  }
  foreach(['profile','forms','sections'] as $field){
   $record[$field]=array_replace($old[$field]??[],array_filter($record[$field]??[],
    static fn($value)=>$value!==null&&$value!==''&&$value!==[]));
  }
  $fields=[];
  foreach(array_merge($old['form_fields']??[],$record['form_fields']??[]) as $field){
   $fieldKey=json_encode([$field['form_name']??'', $field['field_name']??'', $field['sort_order']??0]);
   if(!isset($fields[$fieldKey])||($field['field_value']??'')!=='')$fields[$fieldKey]=$field;
  }
  $record['form_fields']=array_values($fields);
  $links=[];
  foreach(array_merge($old['links']??[],$record['links']??[]) as $link)$links[$link['url']]=$link;
  $record['links']=array_values($links);
  $record['section_status']=array_replace($old['section_status']??[],$statuses);
  $record['complete']=!empty($record['complete'])||!empty($old['complete']);
 return $record;
}
function persistStructuredRecord(int $recordId,array $record):void{
 $profile=is_array($record['profile']??null)?$record['profile']:[];
 $currentPid=(int)(q('SELECT pid FROM import_records WHERE id=?',[$recordId])->fetchColumn()?:0);
 q('REPLACE INTO import_patient_profiles(record_id,full_name,mobile,phone_home,national_id,father_name,marital_status,birth_jalali,referral_source,source_registered_jalali,clinic_registered_jalali,address,medical_conditions,occupation,education,height_cm) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',[
  $recordId,mb_substr((string)($record['name']??''),0,255),mb_substr((string)($profile['mobile']??$record['mobile']??''),0,30),mb_substr((string)($profile['phone_home']??''),0,30),mb_substr((string)($profile['national_id']??$record['national_id']??''),0,20),mb_substr((string)($profile['father_name']??''),0,160),mb_substr((string)($profile['marital_status']??''),0,30),mb_substr((string)($profile['birth_jalali']??''),0,20),mb_substr((string)($profile['referral_source']??''),0,160),mb_substr((string)($profile['source_registered_jalali']??''),0,20),mb_substr((string)($profile['clinic_registered_jalali']??''),0,20),(string)($profile['address']??''),(string)($profile['medical_conditions']??''),mb_substr((string)($profile['occupation']??''),0,160),mb_substr((string)($profile['education']??''),0,160),isset($profile['height_cm'])&&is_numeric($profile['height_cm'])?(int)$profile['height_cm']:null
 ]);
 q('DELETE a FROM import_financial_allocations a JOIN import_financial_transactions t ON t.id=a.transaction_id WHERE t.record_id=?',[$recordId]);
 q("DELETE FROM inventory_movements WHERE source_record_id=? AND movement_type='historical_usage'",[$recordId]);
 foreach(['import_patient_events','import_financial_lines','import_event_services','import_event_goods','import_event_payments','import_patient_form_fields','import_financial_transactions'] as $table)q("DELETE FROM $table WHERE record_id=?",[$recordId]);
 q('DELETE FROM import_financial_summary WHERE record_id=?',[$recordId]);
 $summary=is_array($record['history_summary']??null)?$record['history_summary']:[];
 foreach(array_values($summary['events']??[]) as $eventNo=>$event){
  $event=is_array($event)?$event:[];
  $methods=is_array($event['payment_methods']??null)?$event['payment_methods']:[];
  [$sourcePractitionerId,$therapistId]=importPractitionerMapping((string)($event['practitioner']??''));
  $registrationMethod=mb_substr((string)($event['registration_method']??''),0,160);
  $reason=mb_substr((string)($event['reason']??''),0,255);
  $mode=mb_substr((string)($event['mode']??''),0,120);
  $status=mb_substr((string)($event['status']??''),0,160);
  q('INSERT INTO import_patient_events(record_id,event_no,appointment_code,date_jalali,event_date,time_text,registered_at_jalali,registered_at,registration_method,registration_code,practitioner,source_practitioner_id,therapist_id,reason,reason_code,mode,mode_code,status,status_code,debt_text,debt_toman,credit_toman,service_cost_toman,charge_total_toman,service_items_total_toman,goods_cost_toman,discounts_toman,payments_toman,settled_toman,payment_methods,notes,services,goods,payload) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',[
   $recordId,$eventNo,mb_substr((string)($event['appointment_code']??''),0,40),mb_substr((string)($event['date_jalali']??''),0,20),importSourceDate((string)($event['date_jalali']??'')),mb_substr((string)($event['time']??''),0,20),mb_substr((string)($event['registered_at_jalali']??''),0,40),importSourceDateTime((string)($event['registered_at_jalali']??'')),$registrationMethod,importRegistrationCode($registrationMethod),mb_substr((string)($event['practitioner']??''),0,255),$sourcePractitionerId?:null,$therapistId?:null,$reason,importReasonCode($reason),$mode,importModeCode($mode),$status,importStatusCode($status),mb_substr((string)($event['debt']??''),0,255),isset($event['debt_toman'])?(int)$event['debt_toman']:null,isset($event['credit_toman'])?(int)$event['credit_toman']:null,isset($event['service_cost_toman'])?(int)$event['service_cost_toman']:null,isset($event['charge_total_toman'])?(int)$event['charge_total_toman']:null,isset($event['service_items_total_toman'])?(int)$event['service_items_total_toman']:null,isset($event['goods_cost_toman'])?(int)$event['goods_cost_toman']:null,isset($event['discounts_toman'])?(int)$event['discounts_toman']:null,isset($event['payments_toman'])?(int)$event['payments_toman']:null,isset($event['settled_toman'])?(int)$event['settled_toman']:null,json_encode($methods,JSON_UNESCAPED_UNICODE|JSON_THROW_ON_ERROR),(string)($event['notes']??''),(string)($event['services']??''),(string)($event['goods']??''),json_encode($event,JSON_UNESCAPED_UNICODE|JSON_THROW_ON_ERROR)
  ]);
  foreach(array_values($event['service_items']??[]) as $itemNo=>$item){$name=mb_substr(trim((string)($item['name']??'')),0,255);if($name!==''){$amount=isset($item['amount_toman'])&&$item['amount_toman']!==null?(int)$item['amount_toman']:null;$sourceId=importCatalogId('import_source_services',$name);$serviceId=importServiceMapping($sourceId,$name,$amount,importSourceDate((string)($event['date_jalali']??'')));q('INSERT INTO import_event_services(record_id,event_no,item_no,source_service_id,service_id,service_name,amount_toman) VALUES(?,?,?,?,?,?,?)',[$recordId,$eventNo,$itemNo,$sourceId?:null,$serviceId?:null,$name,$amount]);}}
  foreach(array_values($event['goods_items']??[]) as $itemNo=>$item){$name=mb_substr(trim((string)($item['name']??'')),0,255);if($name!==''){$qty=is_numeric($item['quantity']??null)?(float)$item['quantity']:1.0;$amount=isset($item['amount_toman'])&&$item['amount_toman']!==null?(int)$item['amount_toman']:null;$sourceId=importCatalogId('import_source_goods',$name);$inventoryId=importInventoryItem($sourceId,$name,$amount,$qty);q('INSERT INTO import_event_goods(record_id,event_no,item_no,source_goods_id,inventory_item_id,goods_name,quantity,amount_toman) VALUES(?,?,?,?,?,?,?,?)',[$recordId,$eventNo,$itemNo,$sourceId?:null,$inventoryId?:null,$name,$qty,$amount]);if($inventoryId){$unitPrice=$amount!==null&&$qty>0?(int)round($amount/$qty):null;q("INSERT INTO inventory_movements(item_id,pid,source_record_id,event_no,item_no,appointment_code,movement_type,quantity_delta,unit_price_toman,total_toman,occurred_on,affects_stock,note,created_by) VALUES(?,?,?,?,?,?,'historical_usage',?,?,?,?,0,'مصرف تاریخی انتقال‌یافته از بقراط',0)",[$inventoryId,$currentPid?:null,$recordId,$eventNo,$itemNo,mb_substr((string)($event['appointment_code']??''),0,40),-$qty,$unitPrice,$amount,importSourceDate((string)($event['date_jalali']??''))]);}}}
  foreach($methods as $paymentNo=>$method){q('INSERT INTO import_event_payments(record_id,event_no,payment_no,amount_toman,method) VALUES(?,?,?,?,?)',[$recordId,$eventNo,$paymentNo,isset($method['amount_toman'])?(int)$method['amount_toman']:null,mb_substr((string)($method['method']??''),0,160)]);}
 }
 foreach(array_values($summary['financial_lines']??[]) as $lineNo=>$line){$line=mb_substr(trim((string)$line),0,1000);if($line!=='')q('INSERT INTO import_financial_lines(record_id,line_no,line_text,line_hash) VALUES(?,?,?,?)',[$recordId,$lineNo,$line,hash('sha256',$line)]);}
 $txCounters=[];
 foreach(array_values($summary['transactions']??[]) as $tx){
  $eventNo=is_numeric($tx['event_no']??null)?(int)$tx['event_no']:-1;
  $txNo=$txCounters[$eventNo]??0;$txCounters[$eventNo]=$txNo+1;
  q('INSERT INTO import_financial_transactions(record_id,event_no,tx_no,tx_type,amount_toman,method,date_jalali,tx_date,appointment_code,description,is_snapshot,payload) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',[
   $recordId,$eventNo,$txNo,mb_substr((string)($tx['type']??'unknown'),0,40),
   array_key_exists('amount_toman',$tx)&&$tx['amount_toman']!==null?(int)$tx['amount_toman']:null,
   mb_substr((string)($tx['method']??''),0,160),mb_substr((string)($tx['date_jalali']??''),0,20),importSourceDate((string)($tx['date_jalali']??'')),
   mb_substr((string)($tx['appointment_code']??''),0,40),mb_substr((string)($tx['description']??''),0,500),
   !empty($tx['is_snapshot'])?1:0,json_encode($tx,JSON_UNESCAPED_UNICODE|JSON_THROW_ON_ERROR)
  ]);
  $transactionId=(int)$GLOBALS['db']->lastInsertId();
  foreach(array_values($tx['allocations']??[]) as $allocation){q('INSERT INTO import_financial_allocations(transaction_id,record_id,event_no,appointment_code,amount_toman) VALUES(?,?,?,?,?)',[$transactionId,$recordId,(int)($allocation['event_no']??-1),mb_substr((string)($allocation['appointment_code']??''),0,40),(int)($allocation['amount_toman']??0)]);}
 }
 $finance=is_array($summary['financial_summary']??null)?$summary['financial_summary']:[];
 if($finance)q('INSERT INTO import_financial_summary(record_id,service_revenue_toman,goods_revenue_toman,payments_toman,refunds_toman,discounts_toman,difference_toman,outstanding_toman,credit_balance_toman,payload) VALUES(?,?,?,?,?,?,?,?,?,?)',[
  $recordId,$finance['service_revenue_toman']??null,$finance['goods_revenue_toman']??null,$finance['payments_toman']??null,$finance['refunds_toman']??null,$finance['discounts_toman']??null,$finance['difference_toman']??null,$finance['outstanding_toman']??null,$finance['credit_balance_toman']??null,json_encode($finance,JSON_UNESCAPED_UNICODE|JSON_THROW_ON_ERROR)
 ]);
 $formGroups=[];$formNo=0;
 foreach(array_values($record['form_fields']??[]) as $fieldNo=>$field){$formName=mb_substr((string)($field['form_name']??''),0,160);if(!array_key_exists($formName,$formGroups))$formGroups[$formName]=$formNo++;q('INSERT INTO import_patient_form_fields(record_id,form_no,field_no,form_name,field_name,field_value,field_type,is_meta,sort_order) VALUES(?,?,?,?,?,?,?,?,?)',[$recordId,$formGroups[$formName],$fieldNo,$formName,mb_substr((string)($field['field_name']??''),0,160),(string)($field['field_value']??''),mb_substr((string)($field['field_type']??'text'),0,30),!empty($field['is_meta'])?1:0,(int)($field['sort_order']??$fieldNo)]);}
}
try{$in=json_decode(stream_get_contents(STDIN),true,32,JSON_THROW_ON_ERROR);$op=$in['op']??'';
 if($op==='audit_config'){$c=importConfig();if(!$c['username']||!$c['password_cipher']||!$c['clinic_name'])response(['active'=>false]);$c['password']=importDecrypt($c['password_cipher']);unset($c['password_cipher']);response(['active'=>true,'connection'=>$c,'storage'=>$config['storage']]);}
 // Run and quota DATETIME values use the Tehran session clock from bootstrap.
 if($op==='config'){$r=q("SELECT * FROM import_runs WHERE status='running' AND (not_before IS NULL OR not_before<=NOW()) ORDER BY id LIMIT 1")->fetch();if(!$r)response(['active'=>false]);if(!q("SELECT 1 FROM information_schema.TABLES WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='boghrat_timeline_patients'")->fetchColumn()){
   q("UPDATE import_runs SET status='blocked',message='مهاجرت پایگاه داده Timeline V2 لازم است.' WHERE id=?",[$r['id']]);
   response(['active'=>false]);
  }$c=importConfig();if($r['account_key']!==importAccount($c)){q("UPDATE import_runs SET status='blocked',message='تنظیمات حساب تغییر کرده است.' WHERE id=?",[$r['id']]);response(['active'=>false]);}$c['password']=$c['password_cipher']?importDecrypt($c['password_cipher']):null;unset($c['password_cipher']);
  require_once __DIR__.'/source_id_native.php';
  response(['active'=>true,'run'=>$r,'connection'=>$c,'storage'=>$config['storage'],'source_id_mode'=>sourceIdMode((int)$r['id']),'parallel_tabs'=>importParallelTabs()]);}
 if($op==='rebuild'){$recordId=(int)($in['record_id']??0);if(q('SELECT 1 FROM boghrat_timeline_patients WHERE record_id=?',[$recordId])->fetchColumn())response(['ok'=>false,'error'=>'native_record']);$record=$in['record']??[];$row=q('SELECT r.*,COALESCE(ir.created_by,0) actor FROM import_records r LEFT JOIN import_runs ir ON ir.id=r.run_id WHERE r.id=?',[$recordId])->fetch();if(!$row)response(['error'=>'missing']);$db->beginTransaction();persistStructuredRecord($recordId,$record);if($row['pid']&&function_exists('importApplyProfileArrayToPatient')){importApplyProfileArrayToPatient((int)$row['pid'],is_array($record['profile']??null)?$record['profile']:[],(int)$row['actor']);q("UPDATE inventory_movements SET pid=? WHERE source_record_id=? AND movement_type='historical_usage'",[(int)$row['pid'],$recordId]);importSyncOpeningLedger((int)$row['pid']);importSyncStructuredForms($recordId,(int)$row['pid']);}$db->commit();response(['ok'=>true,'pid'=>$row['pid']?(int)$row['pid']:null]);}
 $id=(int)($in['run_id']??0);$r=q('SELECT * FROM import_runs WHERE id=?',[$id])->fetch();if(!$r)response(['error'=>'missing']);
 if($op==='parallel_retry'){
  $allowed=['source_id_list_changed','list_changed_resume_review','channel_reconnect_exhausted',
    'tab_reopen_exhausted','readiness_timeout','history_tab_restart','attachment_download_restart','browser_transport_retry','reception_tab_closed',
    'manual_browser_unavailable','reception_not_ready','memory_guard','record_generation_restart','runtime_error','worker_process_exit'];
  $code=$in['code']??'';
  if(!is_string($code)||!in_array($code,$allowed,true))response(['ok'=>false,'error'=>'retry_reason_invalid']);
  $db->beginTransaction();
  q('SELECT id FROM import_connections WHERE id=1 FOR UPDATE');
  $current=q('SELECT * FROM import_runs WHERE id=? FOR UPDATE',[$id])->fetch();
  // Never re-enable a manually paused or otherwise stopped run.
  if(!$current||$current['status']!=='running'){$db->rollBack();response(['ok'=>true,'stop'=>true]);}
  // Resume five seconds after the old generation has drained. Keep the
  // exact reason and durable IDs; never advance the failed checkpoint.
  $delay=5;
  $message='بازیابی خودکار موتور پس از '.$delay.' ثانیه؛ اطلاعات ثبت‌شده محفوظ‌اند. علت: '.$code;
  q("UPDATE import_runs SET not_before=DATE_ADD(NOW(),INTERVAL ? SECOND),message=? WHERE id=? AND status='running'",
    [$delay,$message,$id]);
  q("INSERT INTO import_events(run_id,code,page_no,row_no,error_detail) VALUES(?,'parallel_auto_retry',?,?,?)",
    [$id,$current['page_no'],$current['row_no'],json_encode(['reason'=>$code],JSON_THROW_ON_ERROR)]);
  $db->commit();response(['ok'=>true,'delay_seconds'=>$delay]);
 }
 if($op==='parallel_finish'){
  $db->beginTransaction();
  q('SELECT id FROM import_connections WHERE id=1 FOR UPDATE');
  $reasons=['timeline_attachment_ownership_unconfirmed'=>'انتساب مدرک به نوبت نامشخص است','timeline_attachment_date_unconfirmed'=>'تاریخ مدرک قابل تأیید نیست','browser_record_recovery_exhausted'=>'بازیابی ارتباط در یک پرونده ناموفق بود','timeline_position_unconfirmed'=>'موقعیت مدرک قابل تأیید نیست','attachment_source_edits_unconfirmed'=>'تغییرات احتمالی فرم منبع؛ تب برای بررسی محفوظ است','source_edit_state_unconfirmed'=>'وضعیت فرم منبع قابل تأیید نیست','recovery_popup_requires_review'=>'پنجره منبع نیازمند بررسی دستی است','recovery_popup_ambiguous'=>'پنجره‌های منبع مبهم هستند','timeline_form_popup_ambiguous'=>'فرم باز منبع مبهم است','timeline_form_close_unconfirmed'=>'بستن فرم منبع قابل تأیید نیست','memory_guard'=>'کمبود حافظه سرور','page_limit_guard'=>'حد فنی صفحه‌بندی؛ نیازمند بررسی','runtime_error'=>'خطای فنی نیازمند بررسی','source_id_list_changed'=>'تغییر فهرست شناسه‌های منبع','channel_reconnect_exhausted'=>'بازیابی ارتباط مرورگر ناموفق','tab_reopen_exhausted'=>'بازگشایی تب ناموفق','readiness_timeout'=>'آماده‌سازی رابط کاربری ناموفق','history_tab_restart'=>'بازیابی هماهنگ تب سوابق ناموفق؛ نقطه ثبت‌شده محفوظ است','attachment_download_restart'=>'بازیابی هماهنگ دانلود پیوست ناموفق؛ نقطه ثبت‌شده محفوظ است','timeline_download_unconfirmed'=>'دانلود پیوست قابل تأیید نیست','source_id_review_pending'=>'پرونده‌های باقیمانده یا نیازمند بررسی'];
  $code=(string)($in['code']??'');$reason=$reasons[$code]??'نیازمند بررسی';
  q("UPDATE import_runs SET status='paused',message=? WHERE id=? AND status='running'",
    [!empty($in['failed'])?'موتور موازی: '.$reason.'؛ پرونده‌های ثبت‌شده محفوظ‌اند.':'پیمایش موازی پایان یافت.',$id]);
  if(isset($reasons[$code]))q('INSERT INTO import_events(run_id,code,page_no,row_no) VALUES(?,?,?,?)',[$id,$code,$r['page_no'],$r['row_no']]);
  $db->commit();response(['ok'=>true]);
 }
 if($op==='checkpoint_init'){
  importCheckpointSchema();
  $last=q('SELECT * FROM import_checkpoints WHERE run_id=? ORDER BY id DESC LIMIT 1',[$id])->fetch();
  if($last)$last['previous_key']=q('SELECT source_key FROM import_checkpoints WHERE run_id=? AND id<? ORDER BY id DESC LIMIT 1',[$id,$last['id']])->fetchColumn()?:null;
  if(!$last&&(int)$r['processed']>0){
   $last=q('SELECT source_key,source_page page_no,source_row row_no FROM import_records WHERE run_id=? AND (source_page<? OR (source_page=? AND source_row<=?)) ORDER BY source_page DESC,source_row DESC LIMIT 1',[$id,$r['page_no'],$r['page_no'],$r['row_no']])->fetch();
   if($last)$last['status']=(int)$last['page_no']===(int)$r['page_no']&&(int)$last['row_no']===(int)$r['row_no']?'pending':'complete';
  }
  response(['checkpoint'=>$last?:null]);
 }
 if($op==='identity_coverage'){
  response(['legacy'=>(bool)q('SELECT 1 FROM import_identity_observations
   WHERE account_key=? AND parser_verified=0 AND mobile_key IS NULL LIMIT 1',[$r['account_key']])->fetchColumn(),
   'retry_page'=>q('SELECT MIN(page_no) FROM import_identity_observations WHERE account_key=? AND technical_code IS NOT NULL',
    [$r['account_key']])->fetchColumn()]);
 }
 if(in_array($op,['source_id_targets','source_id_snapshot','source_id_page','source_id_progress','source_id_live_init','source_id_live_page','source_id_live_progress','source_id_history_retry','source_id_resume_plan','source_id_observe','source_id_hold'],true)){
  require_once __DIR__.'/source_id_native.php';
  require_once __DIR__.'/mobile_identity.php';
  if(!sourceIdMode($id))response(['ok'=>false,'error'=>'source_id_mode_required']);
  $db->beginTransaction();
  q('SELECT id FROM import_connections WHERE id=1 FOR UPDATE');
  $r=q('SELECT * FROM import_runs WHERE id=? FOR UPDATE',[$id])->fetch();
  if($r['status']!=='running'){$db->rollBack();response(['stop'=>true]);}
  $count=(int)q('SELECT target_count FROM boghrat_source_id_runs WHERE run_id=?',[$id])->fetchColumn();
  if($op==='source_id_live_init'){
   if(!sourceIdLiveMode($id)){
    q('INSERT INTO boghrat_source_id_live_runs(run_id) VALUES(?)',[$id]);
    // Carry forward all attempted checkpoints. Old unobserved snapshots stay
    // intact as historical evidence, but do not consume the live target budget.
    q('INSERT INTO boghrat_source_id_live_targets(run_id,ordinal,page_no,row_no)
       SELECT t.run_id,t.ordinal,k.page_no,k.row_no FROM boghrat_source_id_targets t
       JOIN import_checkpoints k ON k.run_id=t.run_id AND k.source_key=t.source_key
       WHERE t.run_id=?',[$id]);
   }
   $db->commit();response(['ok'=>true,'count'=>$count]);
  }
  if($op==='source_id_resume_plan'){
   if(!sourceIdLiveMode($id))throw new RuntimeException('source_id_live_required');
   $detail=q("SELECT error_detail FROM import_events WHERE run_id=? AND code='parallel_auto_retry' ORDER BY id DESC LIMIT 1",[$id])->fetchColumn();
   $reason=is_string($detail)?(json_decode($detail,true)['reason']??''):'';
   // If a durable page was rejected, fall back to an ordered current-list
   // sweep, otherwise a stale layout would cause a permanent retry loop.
   if(in_array($reason,['source_id_list_changed','list_changed_resume_review'],true)){
    $db->commit();response(['ok'=>true,'rows'=>[]]);
   }
   $rows=q("SELECT l.page_no,l.row_no,t.source_id,
      CASE WHEN k.status='complete' AND m.record_id IS NOT NULL AND p.record_id IS NOT NULL
       AND (SELECT g.status FROM import_media_scans g WHERE g.record_id=m.record_id AND g.source_scope='gallery'
            ORDER BY g.updated_at DESC,g.scope_key DESC LIMIT 1)='complete'
       AND (SELECT g.saved_count=g.expected_count FROM import_media_scans g WHERE g.record_id=m.record_id AND g.source_scope='gallery'
            ORDER BY g.updated_at DESC,g.scope_key DESC LIMIT 1)=1
       AND (SELECT d.status FROM import_media_scans d WHERE d.record_id=m.record_id AND d.source_scope='documents'
            ORDER BY d.updated_at DESC,d.scope_key DESC LIMIT 1)='complete'
       AND (SELECT d.saved_count=d.expected_count FROM import_media_scans d WHERE d.record_id=m.record_id AND d.source_scope='documents'
            ORDER BY d.updated_at DESC,d.scope_key DESC LIMIT 1)=1
       THEN 'complete' WHEN k.status='incomplete' THEN 'incomplete' ELSE 'pending' END AS status,
      CASE WHEN k.status='incomplete' AND COALESCE(k.error_detail,'') LIKE '%coordinated_restart%' THEN 1 ELSE 0 END AS restart
      FROM boghrat_source_id_live_targets l
      JOIN boghrat_source_id_targets t ON t.run_id=l.run_id AND t.ordinal=l.ordinal
      LEFT JOIN import_checkpoints k ON k.run_id=t.run_id AND k.source_key=t.source_key
      LEFT JOIN boghrat_patient_source_ids m ON m.account_key=? AND m.boghrat_patient_id=t.source_id
      LEFT JOIN boghrat_timeline_patients p ON p.record_id=m.record_id AND p.pid=m.pid
      WHERE l.run_id=? ORDER BY l.page_no,l.row_no,t.ordinal",[$r['account_key'],$id])->fetchAll();
   foreach($rows as &$row)$row['restart']=(bool)$row['restart'];unset($row);
   $db->commit();response(['ok'=>true,'rows'=>$rows]);
  }
  if($op==='source_id_history_retry'){
   if(!sourceIdLiveMode($id))throw new RuntimeException('source_id_live_required');
   // The actual target is an admitted immutable source ID, not a row number.
   // Return only its last verified page and known admitted row identities.
   $target=q("SELECT t.ordinal,t.source_id,l.page_no,l.row_no,k.error_code
     FROM boghrat_source_id_live_targets l
     JOIN boghrat_source_id_targets t ON t.run_id=l.run_id AND t.ordinal=l.ordinal
     JOIN import_checkpoints k ON k.run_id=t.run_id AND k.source_key=t.source_key
     WHERE l.run_id=? AND k.status='incomplete' AND k.error_code IN ('readiness_timeout_history_tab','timeline_download_unconfirmed')
     ORDER BY (COALESCE(k.error_detail,'') LIKE '%coordinated_restart%') DESC,t.ordinal LIMIT 1",[$id])->fetch();
   $rows=$target?q("SELECT l.row_no,t.source_id FROM boghrat_source_id_live_targets l
     JOIN boghrat_source_id_targets t ON t.run_id=l.run_id AND t.ordinal=l.ordinal
     WHERE l.run_id=? AND l.page_no=? ORDER BY l.row_no,t.ordinal",[$id,$target['page_no']])->fetchAll():[];
   $db->commit();response(['ok'=>true,'target'=>$target?:null,'rows'=>$rows]);
  }
  if($op==='source_id_live_progress'){
   if(!sourceIdLiveMode($id))throw new RuntimeException('source_id_live_required');
   $stats=q("SELECT COUNT(*) captured,
     COALESCE(SUM(k.status='complete' AND m.record_id IS NOT NULL AND p.record_id IS NOT NULL
       AND (SELECT g.status FROM import_media_scans g WHERE g.record_id=m.record_id AND g.source_scope='gallery'
            ORDER BY g.updated_at DESC,g.scope_key DESC LIMIT 1)='complete'
       AND (SELECT g.saved_count=g.expected_count FROM import_media_scans g
            WHERE g.record_id=m.record_id AND g.source_scope='gallery'
            ORDER BY g.updated_at DESC,g.scope_key DESC LIMIT 1)=1
       AND (SELECT d.status FROM import_media_scans d WHERE d.record_id=m.record_id AND d.source_scope='documents'
            ORDER BY d.updated_at DESC,d.scope_key DESC LIMIT 1)='complete'
       AND (SELECT d.saved_count=d.expected_count FROM import_media_scans d
            WHERE d.record_id=m.record_id AND d.source_scope='documents'
            ORDER BY d.updated_at DESC,d.scope_key DESC LIMIT 1)=1),0) completed,
     COALESCE(SUM(k.status='incomplete'),0) held,
     COALESCE(SUM(k.status IS NULL OR k.status='pending'),0) pending
     FROM boghrat_source_id_live_targets l JOIN boghrat_source_id_targets t ON t.run_id=l.run_id AND t.ordinal=l.ordinal
     LEFT JOIN import_checkpoints k ON k.run_id=t.run_id AND k.source_key=t.source_key
     LEFT JOIN boghrat_patient_source_ids m ON m.account_key=? AND m.boghrat_patient_id=t.source_id
     LEFT JOIN boghrat_timeline_patients p ON p.record_id=m.record_id AND p.pid=m.pid
     WHERE l.run_id=?",[$r['account_key'],$id])->fetch();
   $db->commit();response(['ok'=>true,'count'=>$count,'progress'=>$stats]);
  }
  if($op==='source_id_live_page'){
   if(!sourceIdLiveMode($id))throw new RuntimeException('source_id_live_required');
   $page=$in['page']??0;$ids=$in['ids']??[];
   if(!is_int($page)||$page<1||$page>100000||!is_array($ids)||!array_is_list($ids)||count($ids)<1||count($ids)>10||
      array_filter($ids,fn($x)=>!sourceIdValid($x))||count(array_unique($ids))!==count($ids)){
    $db->rollBack();response(['ok'=>false,'error'=>'source_id_page_unconfirmed']);
   }
   $used=(int)q('SELECT COUNT(*) FROM boghrat_source_id_live_targets WHERE run_id=?',[$id])->fetchColumn();
   $max=(int)q('SELECT COALESCE(MAX(ordinal),0) FROM boghrat_source_id_targets WHERE run_id=?',[$id])->fetchColumn();
   $targets=[];
   $excluded=$in['parallel_excluded']??[];
   if(!is_array($excluded)||!array_is_list($excluded)||count($excluded)>100000||array_filter($excluded,fn($v)=>!sourceIdValid($v))){
    $db->rollBack();response(['ok'=>false,'error'=>'parallel_claim_unconfirmed']);
   }
   foreach($ids as $row=>$sourceId){
    // Another tab owns this ID: do not overwrite its durable location.
    if(in_array($sourceId,$excluded,true))continue;
    $key=sourceIdKey($r['account_key'],$sourceId);
    $target=q('SELECT * FROM boghrat_source_id_targets WHERE run_id=? AND source_id=? FOR UPDATE',[$id,$sourceId])->fetch();
    $live=$target?q('SELECT 1 FROM boghrat_source_id_live_targets WHERE run_id=? AND ordinal=?',[$id,$target['ordinal']])->fetchColumn():false;
    if(!$live && $count>0 && $used>=$count)continue;
    if(!$target){
     $ordinal=++$max;
     q('INSERT INTO boghrat_source_id_targets(run_id,ordinal,source_id,source_key) VALUES(?,?,?,?)',[$id,$ordinal,$sourceId,$key]);
    }else{
     $ordinal=(int)$target['ordinal'];
     if($target['source_key']!==$key)throw new RuntimeException('source_id_key');
    }
    q('INSERT INTO boghrat_source_id_live_targets(run_id,ordinal,page_no,row_no) VALUES(?,?,?,?)
       ON DUPLICATE KEY UPDATE page_no=VALUES(page_no),row_no=VALUES(row_no)',[$id,$ordinal,$page,$row]);
    if(!$live)$used++;
    $entry=q('SELECT status,error_code,counted FROM import_checkpoints WHERE run_id=? AND source_key=?',[$id,$key])->fetch();
    $mapping=q('SELECT m.record_id,m.pid,p.record_id AS native_verified FROM boghrat_patient_source_ids m
     LEFT JOIN boghrat_timeline_patients p ON p.record_id=m.record_id AND p.pid=m.pid
     WHERE m.account_key=? AND m.boghrat_patient_id=?',[$r['account_key'],$sourceId])->fetch();
    $finance=$mapping?q('SELECT status FROM import_finance_reviews WHERE account_key=? AND record_id=?',[$r['account_key'],$mapping['record_id']])->fetchColumn():false;
    $mediaComplete=$mapping && (int)$mapping['record_id']>0 && sourceIdMediaScansComplete((int)$mapping['record_id']);
    // A complete clinical checkpoint is not complete for this importer until
    // both the Gallery and Documents areas have been scanned and verified.
    if($entry && $entry['status']==='complete' && $mapping && $mapping['native_verified'] && !$mediaComplete){
     q("UPDATE import_checkpoints SET status='incomplete',error_code='media_scan_pending'
        WHERE run_id=? AND source_key=? AND status='complete'",[$id,$key]);
     $entry['status']='incomplete';$entry['error_code']='media_scan_pending';
    }
    // A previous ID-based checkpoint may be skipped only when both independent
    // media scans were also completed for the same native patient record.
    if(!$entry && $mapping && $mapping['native_verified'] && $mediaComplete && (!$finance||$finance==='resolved')){
     $prior=q("SELECT k.status FROM import_checkpoints k JOIN import_runs rr ON rr.id=k.run_id
       JOIN boghrat_source_id_runs sr ON sr.run_id=rr.id WHERE rr.account_key=? AND k.source_key=? AND k.run_id<>?
       ORDER BY k.run_id DESC LIMIT 1",[$r['account_key'],$key,$id])->fetchColumn();
     if($prior==='complete'){
      q("INSERT INTO import_checkpoints(run_id,source_key,page_no,row_no,status,counted,error_code) VALUES(?,?,?,?,'complete',1,'')",[$id,$key,$page,$row]);
      q('UPDATE import_runs SET processed=processed+1,duplicates=duplicates+1 WHERE id=?',[$id]);
      $entry=['status'=>'complete','error_code'=>'','counted'=>1];
     }
    }
    $targets[]=['ordinal'=>$ordinal,'source_id'=>$sourceId,'source_key'=>$key,'index'=>$row,
      'status'=>$entry['status']??null,'error_code'=>$entry['error_code']??null,
      'record_id'=>$mapping['record_id']??null,'native_verified'=>$mapping['native_verified']??null,
      'finance_status'=>$finance?:null,'media_complete'=>(bool)$mediaComplete];
   }
   q('UPDATE import_runs SET page_no=?,row_no=0 WHERE id=?',[$page,$id]);
   $db->commit();response(['ok'=>true,'targets'=>$targets,'captured'=>$used]);
  }
  if($op==='source_id_page'){
   $page=$in['page']??0;$ids=$in['ids']??[];
   $base=(is_int($page)&&$page>0&&$page<=intdiv($count+9,10))?($page-1)*10:-1;
   $need=$base>=0?min(10,$count-$base):0;
   if(!$need||!is_array($ids)||!array_is_list($ids)||count($ids)!==$need||
      array_filter($ids,fn($x)=>!sourceIdValid($x))||count(array_unique($ids))!==$need){
    $db->rollBack();response(['ok'=>false,'error'=>'source_id_page_unconfirmed']);
   }
   $existing=q('SELECT source_id FROM boghrat_source_id_targets WHERE run_id=? AND ordinal BETWEEN ? AND ? ORDER BY ordinal FOR UPDATE',[$id,$base+1,$base+$need])->fetchAll(PDO::FETCH_COLUMN);
   if($existing){
    if($existing!==$ids){$db->rollBack();response(['ok'=>false,'error'=>'source_id_list_changed']);}
    $db->commit();response(['ok'=>true,'existing'=>true]);
   }
   $prefix=(int)q('SELECT COUNT(*) FROM boghrat_source_id_targets WHERE run_id=? AND ordinal<=?',[$id,$base])->fetchColumn();
   if($prefix!==$base){$db->rollBack();response(['ok'=>false,'error'=>'source_id_page_gap']);}
   foreach($ids as $sourceId){
    if(q('SELECT 1 FROM boghrat_source_id_targets WHERE run_id=? AND source_id=?',[$id,$sourceId])->fetchColumn()){
     $db->rollBack();response(['ok'=>false,'error'=>'source_id_duplicate_across_pages']);
    }
   }
   foreach($ids as $i=>$sourceId)
    q('INSERT INTO boghrat_source_id_targets(run_id,ordinal,source_id,source_key) VALUES(?,?,?,?)',
      [$id,$base+$i+1,$sourceId,sourceIdKey($r['account_key'],$sourceId)]);
   $db->commit();response(['ok'=>true]);
  }
  if($op==='source_id_progress'){
   $stats=q("SELECT COUNT(*) captured,
     COALESCE(SUM(k.status='complete' AND m.record_id IS NOT NULL),0) completed,
     COALESCE(SUM(k.status='incomplete'),0) held,
     MIN(CASE WHEN k.status IS NULL OR k.status<>'complete' OR m.record_id IS NULL THEN t.ordinal ELSE NULL END) first_open
     FROM boghrat_source_id_targets t
     LEFT JOIN import_checkpoints k ON k.run_id=t.run_id AND k.source_key=t.source_key
     LEFT JOIN boghrat_patient_source_ids m ON m.account_key=? AND m.boghrat_patient_id=t.source_id
     WHERE t.run_id=?",[$r['account_key'],$id])->fetch();
   $db->commit();response(['ok'=>true,'count'=>$count,'progress'=>$stats]);
  }
  if($op==='source_id_snapshot'){
   $ids=$in['ids']??[];
   if(!is_array($ids)||!array_is_list($ids)||count($ids)!==$count||count(array_unique($ids))!==$count||
     array_filter($ids,fn($x)=>!sourceIdValid($x)))throw new RuntimeException('source_id_snapshot');
   if(q('SELECT 1 FROM boghrat_source_id_targets WHERE run_id=? LIMIT 1',[$id])->fetchColumn())
    throw new RuntimeException('source_id_snapshot_exists');
   foreach($ids as $i=>$sourceId)
    q('INSERT INTO boghrat_source_id_targets(run_id,ordinal,source_id,source_key) VALUES(?,?,?,?)',
      [$id,$i+1,$sourceId,sourceIdKey($r['account_key'],$sourceId)]);
   $db->commit();response(['ok'=>true]);
  }
  if($op==='source_id_targets'){
   $page=$in['page']??null;$args=[$r['account_key'],$id];$where='';
   if($page!==null){
    if(!is_int($page)||$page<1||$page>intdiv($count+9,10))throw new RuntimeException('source_id_page');
    $where=' AND t.ordinal BETWEEN ? AND ?';$args[]=($page-1)*10+1;$args[]=min($page*10,$count);
   }
   $targets=q("SELECT t.ordinal,t.source_id,t.source_key,k.status,k.error_code,k.counted,
    f.status finance_status,m.record_id FROM boghrat_source_id_targets t
    LEFT JOIN import_checkpoints k ON k.run_id=t.run_id AND k.source_key=t.source_key
    LEFT JOIN boghrat_patient_source_ids m ON m.account_key=? AND m.boghrat_patient_id=t.source_id
    LEFT JOIN import_finance_reviews f ON f.account_key=m.account_key AND f.record_id=m.record_id
    WHERE t.run_id=?".$where." ORDER BY t.ordinal",$args)->fetchAll();
   $db->commit();response(['ok'=>true,'count'=>$count,'targets'=>$targets]);
  }
  $ordinal=$in['ordinal']??0;
  $target=q('SELECT * FROM boghrat_source_id_targets WHERE run_id=? AND ordinal=? FOR UPDATE',[$id,$ordinal])->fetch();
  if(!$target||$target['source_id']!==($in['source_id']??null))throw new RuntimeException('source_id_target');
  $page=intdiv((int)$ordinal-1,10)+1;$row=((int)$ordinal-1)%10;
  if(sourceIdLiveMode($id)){
   $loc=q('SELECT page_no,row_no FROM boghrat_source_id_live_targets WHERE run_id=? AND ordinal=? FOR UPDATE',[$id,$ordinal])->fetch();
   if(!$loc || (int)$loc['page_no']!==($in['page']??null) || (int)$loc['row_no']!==($in['row']??null)){
    $db->rollBack();response(['ok'=>false,'error'=>'source_id_list_changed']);
   }
   $page=(int)$loc['page_no'];$row=(int)$loc['row_no'];
  }
  if($op==='source_id_observe'){
   $profile=$in['profile']??null;$hash=$in['row_hash']??null;
   if(!is_array($profile)||!is_string($profile['name']??null)||trim($profile['name'])===''||
      !is_string($profile['mobile']??null)||MasihaOtp::mobile($profile['mobile'])!==$profile['mobile']||
      !is_string($profile['national']??null)||($profile['national']!==''&&!mobileIdentityNational($profile['national']))||
      (isset($profile['mobile_secondary'])&&(!is_string($profile['mobile_secondary'])||
       MasihaOtp::mobile($profile['mobile_secondary'])!==$profile['mobile_secondary']||$profile['mobile_secondary']===$profile['mobile']))||
      !is_string($hash)||!preg_match('/^[a-f0-9]{64}$/D',$hash))throw new RuntimeException('source_id_profile');
   q('UPDATE boghrat_source_id_targets SET row_hash=?,profile_hash=?,verified_name=? WHERE run_id=? AND ordinal=?',
     [$hash,mobileIdentityProfileHash($profile),mb_substr(trim($profile['name']),0,255),$id,$ordinal]);
   q('UPDATE import_runs SET page_no=?,row_no=? WHERE id=?',[$page,$row,$id]);
  }else{
   $code=$in['error_code']??'';
   if(!is_string($code)||!preg_match('/^[a-z0-9_]{1,80}$/D',$code))throw new RuntimeException('source_id_hold');
   q("INSERT INTO import_checkpoints(run_id,source_key,page_no,row_no,status,error_code)
      VALUES(?,?,?,?,'incomplete',?) ON DUPLICATE KEY UPDATE
      status=IF(status='complete',status,'incomplete'),error_code=IF(status='complete',error_code,VALUES(error_code))",
      [$id,$target['source_key'],$page,$row,$code]);
   // Structured private diagnostics, no arbitrary browser text, clinical notes or contact data.
   $raw=$in['detail']??[];$details=[];
   if(is_array($raw)){
    if(!array_is_list($raw))$raw=[$raw];
    foreach(array_slice($raw,0,30) as $entry){
     if(!is_array($entry))continue;$item=[];
     foreach(['reason','section','stage','field','card_type'] as $f)if(is_string($entry[$f]??null)&&preg_match('/^[a-z0-9_]{1,100}$/D',$entry[$f]))$item[$f]=$entry[$f];
     foreach(['card','block','code_count','attempt','transaction_count','card_count','candidate_count'] as $f)if(is_int($entry[$f]??null)&&$entry[$f]>=0&&$entry[$f]<=100000)$item[$f]=$entry[$f];
     if($item){
      if(!isset($item['stage']) && isset($item['section']))$item['stage']=$item['section'];
      $details[]=$item;
     }
    }
   }
   $encoded=$details?json_encode($details,JSON_THROW_ON_ERROR):null;
   q("UPDATE import_checkpoints SET error_detail=? WHERE run_id=? AND source_key=? AND status='incomplete'",[$encoded,$id,$target['source_key']]);
   if(q("SELECT 1 FROM import_checkpoints WHERE run_id=? AND source_key=? AND status='incomplete'",[$id,$target['source_key']])->fetchColumn())
    q('INSERT INTO import_events(run_id,code,page_no,row_no,target_ordinal,error_detail) VALUES(?,?,?,?,?,?)',[$id,substr($code,0,40),$page,$row,$ordinal,$encoded]);
   q('UPDATE import_runs SET page_no=?,row_no=? WHERE id=?',[$page,$row+1,$id]);
  }
  $db->commit();response(['ok'=>true]);
 }
 if($op==='identity_page'){
  require_once __DIR__.'/mobile_identity.php';
  $number=$in['page']??0;
  $rows=$in['rows']??null;
  if(!is_int($number)||$number<1||!is_array($rows)||!array_is_list($rows)||!$rows)
   throw new RuntimeException('identity_page');
  $db->beginTransaction();
  $account=$r['account_key'];
  q('SELECT id FROM import_connections WHERE id=1 FOR UPDATE');
  $active=q('SELECT status,processed,total_limit FROM import_runs WHERE id=? FOR UPDATE',[$id])->fetch();
  if($active['status']!=='running'){$db->rollBack();response(['stop'=>true]);}
  if((int)$active['total_limit']>0&&(int)$active['processed']>=(int)$active['total_limit']){
   $db->rollBack();response(['limit'=>true]);
  }
  q('DELETE FROM import_identity_observations WHERE account_key=? AND page_no=?',[$account,$number]);
  $routed=[];$related=[];$legacy=[];$destinationCollisions=[];
  foreach($rows as $index=>$row){
   if(!is_array($row)||!array_is_list($row)||!in_array(count($row),[6,7],true))
    throw new RuntimeException('identity_observation');
   [$hash,$source,$contact,$nationalKey,$mobile,$profile]=$row;
   $issue=$row[6]??null;
   if($issue!==null && ($mobile!=='' || !in_array($issue,['missing_mobile','ambiguous_mobile'],true)))
    throw new RuntimeException('identity_technical_code');
   $issue=$issue??($mobile===''?'missing_mobile':($profile===null?'profile_identity_mismatch':null));
   foreach(array_slice($row,0,4) as $field=>$value)
    if(!(is_string($value)&&preg_match('/^[a-f0-9]{64}$/D',$value))&&!($field>=2&&$value===null))
     throw new RuntimeException('identity_observation');
   if(!is_string($mobile)||($mobile!=='' && MasihaOtp::mobile($mobile)!==$mobile))
    throw new RuntimeException('identity_mobile');
   if($profile!==null && (!is_array($profile) || !is_string($profile['name']??null) ||
      trim($profile['name'])==='' || $mobile==='' || ($profile['mobile']??null)!==$mobile ||
      !is_string($profile['national']??null) ||
      (isset($profile['mobile_secondary']) && (!is_string($profile['mobile_secondary']) || MasihaOtp::mobile($profile['mobile_secondary'])!==$profile['mobile_secondary'] || $profile['mobile_secondary']===$mobile)) ||
      ($profile['national']!=='' && !mobileIdentityNational($profile['national'])) ||
      ($nationalKey && $profile['national']!=='' && $nationalKey!==mobileIdentityKey('national',$profile['national']))))
    throw new RuntimeException('identity_profile');
   $mobileKey=$mobile!==''?mobileIdentityKey('mobile',$mobile):null;
   $nationalKey=$nationalKey?:(!empty($profile['national'])?mobileIdentityKey('national',$profile['national']):null);
   q('INSERT INTO import_identity_observations
     (account_key,page_no,row_no,row_hash,source_key,contact_key,mobile_key,national_key,profile_hash,mobile_observed,
      parser_verified,technical_code)
     VALUES(?,?,?,?,?,?,?,?,?,1,1,?)',[$account,$number,$index,$hash,$source,$contact,$mobileKey,$nationalKey,
                                      $profile?mobileIdentityProfileHash($profile):null,$issue]);
  }
  foreach($rows as $index=>[$hash,$source,$contact,$nationalKey,$mobile,$profile]){
   $observed=q('SELECT * FROM import_identity_observations WHERE account_key=? AND page_no=? AND row_no=?',
     [$account,$number,$index])->fetch();
   $route=$profile?mobileIdentityRoute($r,$profile,[$source,$contact,$observed['national_key']],$number,$index):null;
   $key=$route['key']??null;
   $legacy[$index]=$route['flags']??[];
   $destinationCollisions[$index]=$route['mobile_collision']??false;
   if(!$profile){
    $keys=array_filter([$source,$contact,$observed['national_key'],$observed['mobile_key']]);
    $marks=implode(',',array_fill(0,count($keys),'?'));
    $phoneMatch=$mobile!==''?' OR '.mobileIdentitySuffix('mobile').'=?':'';
    $candidates=q("SELECT source_key,mobile FROM import_records WHERE account_key=?
     AND (source_key IN ($marks)$phoneMatch)",[$account,...array_values($keys),...($mobile!==''?[substr($mobile,1)]:[])])->fetchAll();
    foreach($candidates as $candidate)
     if(in_array($candidate['source_key'],$keys,true) || mobileIdentityStoredMobile($candidate['mobile']??'')===$mobile)
      $legacy[$index][]=$candidate['source_key'];
   }
   q('UPDATE import_identity_observations SET canonical_key=? WHERE account_key=? AND page_no=? AND row_no=?',
     [$key,$account,$number,$index]);
   $routed[]=[$hash,$source,$contact,$key];
  }
  foreach($routed as $index=>[$hash,$source,$contact,$key]){
   $sighting=q('SELECT mobile_key,national_key,technical_code FROM import_identity_observations
    WHERE account_key=? AND page_no=? AND row_no=?',[$account,$number,$index])->fetch();
   $matches=q('SELECT page_no,row_no,row_hash,source_key,contact_key,canonical_key,mobile_key,national_key
    FROM import_identity_observations WHERE account_key=? AND (parser_verified=1 OR mobile_key IS NOT NULL)
     AND (source_key=? OR canonical_key=? OR contact_key=? OR mobile_key=? OR national_key=?
     OR source_key=? OR canonical_key=?)
    ORDER BY page_no,row_no',[$account,$source,$key,$contact,$sighting['mobile_key'],$sighting['national_key'],
                             $sighting['national_key'],$sighting['national_key']])->fetchAll();
   $related[$index]=$matches;
   $sameMobile=$sighting['mobile_key']?array_values(array_filter($matches,
    fn($match)=>$match['mobile_key']===$sighting['mobile_key'])):[];
   if(count($sameMobile)>1 || $destinationCollisions[$index]){
    $members=$destinationCollisions[$index]?$legacy[$index]:[];
    foreach($sameMobile as $match)
     array_push($members,$match['source_key'],$match['canonical_key'],$match['mobile_key'],$match['national_key'],$match['contact_key']);
    $locations=array_map(fn($match)=>[(int)$match['page_no'],(int)$match['row_no']],$sameMobile);
    $hashes=array_column($sameMobile,'row_hash');
    sort($hashes,SORT_STRING);
    mobileIdentityHold($account,$sighting['mobile_key'],hash('sha256',json_encode($hashes,JSON_THROW_ON_ERROR)),
     $locations,$members);
   }
   $contradictions=array_filter($matches,fn($match)=>$match['mobile_key']!==$sighting['mobile_key']);
   $issue=$sighting['technical_code']??($contradictions?'source_identity_conflict':
    (!$key && count($sameMobile)<=1 && !$destinationCollisions[$index]?'destination_identity_conflict':null));
   if($issue)
    q('UPDATE import_identity_observations SET technical_code=? WHERE account_key=? AND page_no=? AND row_no=?',
      [$issue,$account,$number,$index]);
  }
  // Keep the original revision, locations and membership with the audit.
  // Wait until every original location has fresh evidence or a confirmed absent page.
  mobileIdentityReassessArtifacts($account,$id,$number);
  $db->commit();
  response(['rows'=>$routed,'related'=>$related,'legacy'=>(object)$legacy]);
 }
 if($op==='identity_page_missing'){
  $number=$in['page']??0;
  if(!is_int($number)||$number<2)throw new RuntimeException('identity_page');
  $db->beginTransaction();
  q('SELECT id FROM import_connections WHERE id=1 FOR UPDATE');
  if(q('SELECT status FROM import_runs WHERE id=? FOR UPDATE',[$id])->fetchColumn()==='running'){
   q('DELETE FROM import_identity_observations WHERE account_key=? AND page_no>=?',[$r['account_key'],$number]);
   mobileIdentityReassessArtifacts($r['account_key'],$id,$number,true);
  }
  $db->commit();
  response(['ok'=>true]);
 }
 if($op==='identity_exception'){
  $db->beginTransaction();
  q('SELECT id FROM import_connections WHERE id=1 FOR UPDATE');
  if(q('SELECT status FROM import_runs WHERE id=? FOR UPDATE',[$id])->fetchColumn()!=='running'){
   $db->rollBack();response(['stop'=>true]);
  }
  $observed=q('SELECT row_hash FROM import_identity_observations
    WHERE account_key=? AND page_no=? AND row_no=? AND parser_verified=1 FOR UPDATE',
    [$r['account_key'],(int)$in['page'],(int)$in['row']])->fetchColumn();
  if(!$observed || $observed!==($in['row_hash']??null))throw new RuntimeException('identity_exception_evidence');
  q("UPDATE import_identity_observations SET technical_code='identity_recheck_failed'
    WHERE account_key=? AND page_no=? AND row_no=?",[$r['account_key'],(int)$in['page'],(int)$in['row']]);
  $db->commit();response(['ok'=>true]);
 }
 if($op==='identity_review_reopen'){
  q("UPDATE import_identity_reviews c JOIN import_runs r ON r.account_key=c.account_key
     SET c.applied_at=NULL WHERE r.id=? AND r.status='running' AND c.source_key=? AND c.parser_artifact_at IS NULL",
     [$id,(string)($in['source_key']??'')]);
  response(['ok'=>true]);
 }
 if($op==='identity_cases'){
  $cases=q('SELECT source_key,revision,locations,member_count,member_keys,decision,evidence,
                 decision_version version,applied_at FROM import_identity_reviews WHERE account_key=? AND parser_artifact_at IS NULL AND (mobile_reassessed_at IS NULL OR applied_at IS NULL)',
                 [$r['account_key']])->fetchAll();
  foreach($cases as &$case){
   foreach(['locations','member_keys','evidence'] as $field)$case[$field]=json_decode($case[$field],true,512,JSON_THROW_ON_ERROR);
   if($case['decision']==='pending')$case['evidence']=[];
  }
  unset($case);
  response(['cases'=>$cases]);
 }
 if($op==='identity_review_list'){
  $members=[];
  foreach(q('SELECT source_key,member_keys FROM import_identity_reviews WHERE account_key=? AND parser_artifact_at IS NULL',[$r['account_key']])->fetchAll() as $case)
   $members[$case['source_key']]=json_decode($case['member_keys'],true,512,JSON_THROW_ON_ERROR);
  response(['cases'=>array_keys($members),'members'=>(object)$members,'unresolved'=>importIdentityReviewCount($r['account_key']),'technical'=>importIdentityTechnicalCount($r['account_key'])]);
 }
 if(in_array($op,['identity_review_observe','identity_review_applied'],true))
  response(['ok'=>false,'error'=>'identity_review_requires_observed_mobile_group']);
 if($op==='finance_pending')response(['pending'=>importFinancePending($r['account_key'])]);
 if($op==='finance_retry_locations'){
  response(['entries'=>q("SELECT page_no FROM import_finance_reviews WHERE account_key=? AND status='retry_requested'",
    [$r['account_key']])->fetchAll()]);
 }
 if($op==='legacy_name_state'){
  $keys=$in['keys']??null;
  if(!is_array($keys)||!array_is_list($keys)||!$keys||count($keys)>200)throw new RuntimeException('keys');
  foreach($keys as $key)if(!is_string($key)||!preg_match('/^[a-f0-9]{64}$/D',$key))throw new RuntimeException('key');
  $marks=implode(',',array_fill(0,count($keys),'?'));
  $found=q("SELECT EXISTS(SELECT 1 FROM import_records WHERE account_key=? AND source_key IN ($marks))
      OR EXISTS(SELECT 1 FROM import_checkpoints c JOIN import_runs r ON r.id=c.run_id
                WHERE r.account_key=? AND c.source_key IN ($marks))",
       [$r['account_key'],...$keys,$r['account_key'],...$keys])->fetchColumn();
  response(['ok'=>true,'found'=>(bool)$found]);
 }
 if($op==='patient_states'){
  $keys=$in['keys']??[];
  if(!is_array($keys)||count($keys)>200)throw new RuntimeException('keys');
  $patients=[];
  if($keys){
   foreach($keys as $key)if(!is_string($key)||!preg_match('/^[0-9a-f]{64}$/D',$key))throw new RuntimeException('key');
   $marks=implode(',',array_fill(0,count($keys),'?'));
   foreach(q("SELECT ir.source_key,p.pid linked_pid,done.record_id native_record,SHA2(p.phone_cell_secondary,256) secondary_mobile_hash
     FROM import_records ir LEFT JOIN patients p ON p.pid=ir.pid
     LEFT JOIN boghrat_timeline_patients done ON done.record_id=ir.id AND done.pid=p.pid
     WHERE ir.account_key=? AND ir.source_key IN ($marks)",[$r['account_key'],...$keys])->fetchAll() as $row){
    $patients[$row['source_key']]=['archived'=>true,'linked'=>(bool)$row['linked_pid'],'repair'=>!$row['native_record'],'secondary_mobile_hash'=>$row['secondary_mobile_hash']];
   }
   foreach(q("SELECT source_key,status,counted,error_code FROM import_checkpoints WHERE run_id=? AND source_key IN ($marks)",[$id,...$keys])->fetchAll() as $row){
    $patients[$row['source_key']]['status']=$row['status'];
    $patients[$row['source_key']]['counted']=(bool)$row['counted'];
    if (in_array($row['error_code'],['patient_identity_conflict','profile_identity_mismatch','duplicate_patient_identity','identity_review_replaced'],true))
     $patients[$row['source_key']]['predecessor_verified']=false;
   }
   foreach(q("SELECT source_key,status FROM import_finance_reviews WHERE account_key=?
     AND status<>'resolved' AND source_key IN ($marks)",[$r['account_key'],...$keys])->fetchAll() as $row)
    $patients[$row['source_key']]['finance_status']=$row['status'];
  }
  response(['patients'=>(object)$patients]);
 }
 if($op==='checkpoint_queue'){
  response(['entries'=>q("SELECT queued.*,
   (SELECT prior.source_key FROM import_checkpoints prior
    WHERE prior.run_id=queued.run_id AND prior.id<queued.id ORDER BY prior.id DESC LIMIT 1) previous_key
   FROM import_checkpoints queued
   WHERE queued.run_id=? AND queued.status IN ('incomplete','pending') ORDER BY queued.id",[$id])->fetchAll()]);
 }
 if(in_array($op,['checkpoint_begin','checkpoint_finish'],true)){
  if($op==='checkpoint_finish')require_once __DIR__.'/source_id_native.php';
  $key=(string)($in['source_key']??'');
  if(!preg_match('/^[0-9a-f]{64}$/D',$key))throw new RuntimeException('key');
  $page=max(1,(int)$in['page']);$row=max(0,(int)$in['row']);$revisit=!empty($in['revisit']);
  $db->beginTransaction();
  $r=q('SELECT * FROM import_runs WHERE id=? FOR UPDATE',[$id])->fetch();
  if($r['status']!=='running'){$db->commit();response(['ok'=>false,'stop'=>true]);}
  $entry=q('SELECT * FROM import_checkpoints WHERE run_id=? AND source_key=? FOR UPDATE',[$id,$key])->fetch();
  if($op==='checkpoint_begin'){
   if($revisit){
    if(!$entry||$entry['status']!=='incomplete')throw new RuntimeException('checkpoint_queue');
   }else{
    if($entry&&$entry['status']==='complete'&&!empty($in['repair'])){
     q("UPDATE import_checkpoints SET status='pending',revisited=0,error_code='' WHERE id=?",[$entry['id']]);
     $entry['status']='pending';
    }
    if($entry&&$entry['status']!=='pending'){$db->commit();response(['ok'=>false,'error'=>'list_changed_resume_review']);}
    $legacy=(bool)q('SELECT id FROM import_records WHERE run_id=? AND source_key=?',[$id,$key])->fetchColumn();
    q('INSERT INTO import_checkpoints(run_id,source_key,page_no,row_no,counted) VALUES(?,?,?,?,?) ON DUPLICATE KEY UPDATE page_no=VALUES(page_no),row_no=VALUES(row_no)',[$id,$key,$page,$row,(int)$legacy]);
    q('UPDATE import_runs SET page_no=?,row_no=? WHERE id=?',[$page,$row,$id]);
   }
  }else{
   if(!$entry||$entry['status']!==($revisit?'incomplete':'pending'))throw new RuntimeException('checkpoint_missing');
   $error=preg_replace('/[^a-z0-9_]/','',substr((string)($in['error_code']??''),0,80));
   q('UPDATE import_checkpoints SET status=?,error_code=?,revisited=? WHERE id=?',[$error===''?'complete':'incomplete',$error,(int)$revisit,$entry['id']]);
   if(!$revisit){
    q('UPDATE import_checkpoints SET page_no=?,row_no=? WHERE id=?',[$page,$row,$entry['id']]);
    q('UPDATE import_runs SET page_no=?,row_no=? WHERE id=?',[$page,$row+1,$id]);
   }
   if($error==='' && sourceIdMode($id) && array_key_exists('new_record',$in) && !(int)$entry['counted']){
    $newRecord=!empty($in['new_record']);
    q('UPDATE import_checkpoints SET counted=1 WHERE id=?',[$entry['id']]);
    q('UPDATE import_runs SET processed=processed+1,saved=saved+?,duplicates=duplicates+? WHERE id=?',
      [$newRecord?1:0,$newRecord?0:1,$id]);
   }
  }
  $db->commit();response(['ok'=>true]);
 }
 if($op==='media_save'){
  $recordId=(int)($in['record_id']??0);$record=q('SELECT id,pid,source_key FROM import_records WHERE id=? AND account_key=?',[$recordId,$r['account_key']])->fetch();
  if(!$record)response(['ok'=>false,'error'=>'record_missing']);
  if(!empty($record['source_key'])&&importIdentityQuarantined($r['account_key'],$record['source_key']))
   response(['ok'=>false,'error'=>'patient_identity_conflict']);
  if($r['status']!=='running')response(['ok'=>false,'stop'=>true]);
  $scope=(string)($in['source_scope']??'');if(!in_array($scope,['gallery','appointment','documents'],true))throw new RuntimeException('media_scope');
  $eventNo=$scope==='appointment'&&isset($in['event_no'])?max(0,(int)$in['event_no']):null;
  $sourceKey=(string)($in['source_key']??'');$sha=(string)($in['content_sha256']??'');
  if(!preg_match('/^[0-9a-f]{64}$/D',$sourceKey)||!preg_match('/^[0-9a-f]{64}$/D',$sha))throw new RuntimeException('media_hash');
  $paths=importMediaPaths();$tmpRoot=realpath($paths['tmp']);$temp=realpath((string)($in['temp_path']??''));
  if(!$tmpRoot||!$temp||!str_starts_with($temp,$tmpRoot.DIRECTORY_SEPARATOR)||!is_file($temp))throw new RuntimeException('media_temp_path');
  $bytes=(int)filesize($temp);if($bytes<1||$bytes>10*1024*1024){@unlink($temp);throw new RuntimeException('media_size');}
  $mime=(new finfo(FILEINFO_MIME_TYPE))->file($temp);
  if(!in_array($mime,['image/jpeg','image/png','image/webp','image/gif','image/tiff','image/bmp','image/x-ms-bmp','application/pdf'],true)){@unlink($temp);throw new RuntimeException('media_type');}
  $actualSha=hash_file('sha256',$temp);if(!hash_equals($sha,(string)$actualSha)){@unlink($temp);throw new RuntimeException('media_hash_mismatch');}
  $db->beginTransaction();
  $r=q('SELECT * FROM import_runs WHERE id=? FOR UPDATE',[$id])->fetch();
  if($r['status']!=='running'){$db->commit();@unlink($temp);response(['ok'=>false,'stop'=>true]);}
  $existing=q('SELECT id,document_id,status FROM import_media WHERE record_id=? AND source_key=?',[$recordId,$sourceKey])->fetch();
  if($existing){$db->commit();@unlink($temp);if($existing['status']!=='attached'&&(int)$record['pid']>0){importAttachMediaToPatient($recordId,(int)$record['pid']);$existing=q('SELECT id,document_id,status FROM import_media WHERE id=?',[(int)$existing['id']])->fetch();}response(['ok'=>true,'duplicate'=>true,'media_id'=>(int)$existing['id'],'document_id'=>$existing['document_id']?(int)$existing['document_id']:null,'status'=>$existing['status']]);}
  $same=q("SELECT storage_name,document_id,status FROM import_media WHERE record_id=? AND content_sha256=? AND status IN ('stored','attached') ORDER BY id LIMIT 1",[$recordId,$sha])->fetch();
  if($same){$storageName=(string)$same['storage_name'];$documentId=$same['document_id']?(int)$same['document_id']:null;$status=(string)$same['status'];@unlink($temp);}
  else{
   $used=(int)q('SELECT (SELECT COALESCE(SUM(bytes),0) FROM import_records)+(SELECT COALESCE(SUM(bytes),0) FROM import_versions)+(SELECT COALESCE(SUM(bytes),0) FROM import_media)')->fetchColumn();
   if(((int)$r['storage_mb']>0&&$used+$bytes>(int)$r['storage_mb']*1048576)||disk_free_space($config['storage'])<536870912){@unlink($temp);q("UPDATE import_runs SET status='space',message='سقف آرشیو یا فضای آزاد برای تصاویر کافی نیست.' WHERE id=?",[$id]);$db->commit();response(['ok'=>false,'stop'=>true,'error'=>'media_storage_limit']);}
   $ext=match($mime){'image/jpeg'=>'jpg','image/png'=>'png','image/webp'=>'webp','image/gif'=>'gif','image/tiff'=>'tif','image/bmp'=>'bmp','image/x-ms-bmp'=>'bmp','application/pdf'=>'pdf'};$storageName=bin2hex(random_bytes(24)).'.'.$ext;$target=$paths['staged'].'/'.$storageName;
   if(!@rename($temp,$target)){if(!@copy($temp,$target)){@unlink($temp);throw new RuntimeException('media_store_failed');}@unlink($temp);}
   @chmod($target,0600);$documentId=null;$status='stored';
  }
  $date=MasihaOtp::digits(mb_substr(trim((string)($in['source_date_jalali']??'')),0,20));
  $code=mb_substr(trim((string)($in['appointment_code']??'')),0,40);
  $identity=(string)($in['source_identity_hash']??'');if(!preg_match('/^[0-9a-f]{64}$/D',$identity))$identity='';
  $name=mb_substr(basename((string)($in['original_name']??'')),0,255);
  try{
   q('INSERT INTO import_media(record_id,source_key,source_scope,event_no,appointment_code,source_date_jalali,source_identity_hash,original_name,mime,bytes,content_sha256,storage_name,document_id,status) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)',[$recordId,$sourceKey,$scope,$eventNo,$code,$date,$identity,$name,$mime,$bytes,$sha,$storageName,$documentId,$status]);
   $mediaId=(int)$db->lastInsertId();$db->commit();
  }catch(Throwable $ex){if($db->inTransaction())$db->rollBack();if(isset($target))@unlink($target);throw $ex;}
  $attachStats=null;if((int)($record['pid']??0)>0)$attachStats=importAttachMediaToPatient($recordId,(int)$record['pid']);
  $saved=q('SELECT document_id,status FROM import_media WHERE id=?',[$mediaId])->fetch();
  response(['ok'=>true,'duplicate'=>false,'media_id'=>$mediaId,'document_id'=>$saved['document_id']?(int)$saved['document_id']:null,'status'=>$saved['status'],'attach'=>$attachStats]);
 }
 if($op==='media_scan'){
  if($r['status']!=='running')response(['ok'=>false,'stop'=>true]);
  $recordId=(int)($in['record_id']??0);if(!q('SELECT id FROM import_records WHERE id=? AND account_key=?',[$recordId,$r['account_key']])->fetchColumn())response(['ok'=>false,'error'=>'record_missing']);
  $scope=(string)($in['source_scope']??'');if(!in_array($scope,['gallery','documents','appointment'],true))throw new RuntimeException('media_scope');
  $scopeKey=(string)($in['scope_key']??'');if(!preg_match('/^(gallery(?::original)?|documents|appointment:[a-f0-9]{32})$/D',$scopeKey))throw new RuntimeException('media_scope_key');
  $status=(string)($in['status']??'partial');if(!in_array($status,['pending','partial','complete','error'],true))$status='error';
  $eventNo=$scope==='appointment'&&isset($in['event_no'])?max(0,(int)$in['event_no']):null;
  $db->beginTransaction();
  if(q('SELECT status FROM import_runs WHERE id=? FOR UPDATE',[$id])->fetchColumn()!=='running'){
   $db->commit();response(['ok'=>false,'stop'=>true]);
  }
  q('INSERT INTO import_media_scans(record_id,scope_key,source_scope,event_no,expected_count,found_count,saved_count,status,error_code) VALUES(?,?,?,?,?,?,?,?,?) ON DUPLICATE KEY UPDATE expected_count=VALUES(expected_count),found_count=VALUES(found_count),saved_count=VALUES(saved_count),status=VALUES(status),error_code=VALUES(error_code),event_no=VALUES(event_no)',[
   $recordId,$scopeKey,$scope,$eventNo,max(0,min(10000,(int)($in['expected_count']??0))),max(0,min(10000,(int)($in['found_count']??0))),max(0,min(10000,(int)($in['saved_count']??0))),$status,preg_replace('/[^a-z0-9_]/i','',substr((string)($in['error_code']??''),0,80))
  ]);
  $db->commit();response(['ok'=>true]);
 }
 if($op==='media_scan_state'){
  $recordId=(int)($in['record_id']??0);$rows=q('SELECT s.scope_key,s.source_scope,s.event_no,s.expected_count,s.found_count,s.saved_count,s.status,s.error_code FROM import_media_scans s JOIN import_records ir ON ir.id=s.record_id WHERE s.record_id=? AND ir.account_key=? ORDER BY s.scope_key',[$recordId,$r['account_key']])->fetchAll();response(['scans'=>$rows]);
 }
 if($op==='cursor'){$p=max(1,(int)($in['page']??1));$row=max(0,(int)($in['row']??0));q("UPDATE import_runs SET page_no=?,row_no=? WHERE id=? AND status='running'",[$p,$row,$id]);response(['ok'=>true]);}
 if($op==='state'){
  $previous=(string)($in['previous_key']??'');
  $previousExists=$previous===''||
   (bool)q("SELECT 1 FROM import_records ir JOIN patients p ON p.pid=ir.pid
   WHERE ir.account_key=? AND ir.source_key=? AND NOT EXISTS (
     SELECT 1 FROM import_checkpoints ic WHERE ic.run_id=? AND ic.source_key=ir.source_key
       AND ic.error_code IN ('patient_identity_conflict','profile_identity_mismatch','duplicate_patient_identity','identity_review_replaced'))",
   [$r['account_key'],$previous,$id])->fetchColumn();
  if($previous!==''&&importIdentityQuarantined($r['account_key'],$previous))$previousExists=false;
  response(['run'=>$r,'free'=>disk_free_space($config['storage']),'previous_exists'=>$previousExists]);
 }
 if($op==='stop'&&($in['code']??'')==='readiness_timeout'){
  $page=max(1,(int)($in['page']??$r['page_no']));
  $row=max(0,(int)($in['row']??$r['row_no']));
  $stage=preg_replace('/[^a-z0-9_ >:]/','',substr((string)($in['stage']??'unknown'),0,100));
  $message="بارگذاری در زمان مجاز کامل نشد. انتقال را دستی ادامه دهید. stage=$stage page=$page row=".($row+1);
  $db->beginTransaction();
  $current=q('SELECT status FROM import_runs WHERE id=? FOR UPDATE',[$id])->fetchColumn();
  if($current!=='running'){$db->commit();response(['ok'=>true,'stop'=>true]);}
  // Outside a record, retry the normal verified checkpoint recovery after 5s.
  // Limit repeated automatic starts at the same location to avoid infinite loops.
  if(($in['auto_retry']??false)===true){
   $tries=(int)q("SELECT COUNT(*) FROM import_events WHERE run_id=? AND code='readiness_retry' AND page_no=? AND row_no=?",[$id,$page,$row])->fetchColumn();
   if($tries<3){
    q("UPDATE import_runs SET not_before=DATE_ADD(NOW(),INTERVAL 5 SECOND),message=? WHERE id=? AND status='running'",
      ["تلاش مجدد خودکار پس از ۵ ثانیه. stage=$stage page=$page row=".($row+1),$id]);
    q("INSERT INTO import_events(run_id,code,page_no,row_no) VALUES(?,'readiness_retry',?,?)",[$id,$page,$row]);
    $db->commit();response(['ok'=>true,'retry'=>true]);
   }
  }
  q("UPDATE import_runs SET status='blocked',message=? WHERE id=? AND status='running'",[$message,$id]);
  q("INSERT INTO import_events(run_id,code,page_no,row_no) VALUES(?,'readiness_timeout',?,?)",[$id,$page,$row]);
  $db->commit();response(['ok'=>true]);
 }
 if($op==='stop'&&(in_array($in['code']??'',['identity_review_pending','identity_technical_pending','finance_review_pending'],true)||($in['status']??'')==='complete')){
  $db->beginTransaction();
  q('SELECT id FROM import_runs WHERE id=? FOR UPDATE',[$id]);
  $remaining=importIdentityReviewCount($r['account_key']);
  $queued=(bool)q("SELECT 1 FROM import_checkpoints WHERE run_id=? AND status IN ('pending','incomplete') LIMIT 1",[$id])->fetchColumn();
  $financePending=importFinancePending($r['account_key']);
  $technical=importIdentityTechnicalCount($r['account_key']);
  if($remaining||$technical||$financePending||$queued){
   q("UPDATE import_runs SET status='blocked',message=? WHERE id=? AND status='running'",
     ['پایان بررسی فهرست. موارد هویت حل‌نشده: '.$remaining.' · خطاهای فنی هویت: '.$technical.
       ($financePending?' · موارد مالی در انتظار بررسی هستند.':''),$id]);
   q("INSERT INTO import_events(run_id,code,page_no,row_no) VALUES(?,?,?,?)",
     [$id,$remaining?'identity_review_pending':($technical?'identity_technical_pending':($financePending?'finance_review_pending':'reconciliation_incomplete')),$r['page_no'],$r['row_no']]);
   $db->commit();response(['ok'=>true]);
  }
  if(($in['status']??'')==='complete'){
   q("UPDATE import_runs SET status='complete',message=? WHERE id=? AND status='running'",
     ['به پایان صفحه‌بندی فهرست رسیدیم. رکوردهای آرشیو را بررسی کنید.',$id]);
   q('INSERT INTO import_events(run_id,code,page_no,row_no) VALUES(?,?,?,?)',
     [$id,preg_replace('/[^a-z_]/','',substr((string)($in['code']??'complete'),0,40)),$r['page_no'],$r['row_no']]);
   $db->commit();response(['ok'=>true]);
  }
  $db->commit();
 }
 if($op==='stop'){$status=in_array($in['status']??'',['blocked','error','complete','space','limit'])?$in['status']:'error';$messages=['blocked'=>'ورود، تأیید انسانی یا سطح دسترسی نیاز به بررسی دارد.','error'=>'ساختار صفحه یا اتصال معتبر نبود؛ برای جلوگیری از جاافتادن پرونده انتقال متوقف شد.','complete'=>'به پایان صفحه‌بندی فهرست رسیدیم. رکوردهای آرشیو را بررسی کنید.','limit'=>'سقف کل بررسی پرونده‌ها تکمیل شد.','space'=>'سقف آرشیو یا حداقل فضای آزاد دیسک رعایت نشده؛ انتقال متوقف شد.'];if(in_array($status,['complete','limit'],true)){$remaining=(int)q("SELECT COUNT(*) FROM import_checkpoints WHERE run_id=? AND status='incomplete'",[$id])->fetchColumn();if($remaining)$messages['complete'].=' تعداد رکوردهای ناقص در صف: '.$remaining;}if($status==='blocked'&&in_array($in['code']??'',['manual_login_required','human_verification','verification_required','otp_required','session_expired','session_lost_after_login'],true))$messages['blocked']='در مرورگر همین صفحه وارد بقراط شوید یا تأیید ورود را تکمیل کنید. سپس انتقال را دستی ادامه دهید.';if($status==='blocked'&&($in['code']??'')==='manual_browser_unavailable')$messages['blocked']='مرورگر ورود در دسترس نیست یا با حساب این انتقال مطابقت ندارد.';if($status==='blocked'&&($in['code']??'')==='source_id_review_pending')$messages['blocked']='پیمایش انجام شد؛ پرونده‌های ناقص یا نیازمند بررسی باقی مانده‌اند.';if($status==='blocked'&&($in['code']??'')==='appointment_status_unconfirmed')$messages['blocked']='وضعیت نوبت در منبع قابل تأیید نبود.';if(($in['code']??'')==='previous_patient_unlinked')$messages[$status]='مراجعه قبلی هنوز پرونده متصل در مقصد ندارد؛ پیش از ادامه باید تکمیل شود.';q("UPDATE import_runs SET status=?,message=? WHERE id=? AND status='running'",[$status,$messages[$status],$id]);q('INSERT INTO import_events(run_id,code,page_no,row_no) VALUES(?,?,?,?)',[$id,preg_replace('/[^a-z_]/','',substr((string)($in['code']??$status),0,40)),$r['page_no'],$r['row_no']]);response(['ok'=>true]);}
 if($op==='reserve'){$db->beginTransaction();$r=q('SELECT * FROM import_runs WHERE id=? FOR UPDATE',[$id])->fetch();if($r['status']!=='running'){$db->commit();response(['ok'=>false,'stop'=>true]);}$retryCurrent=(bool)q('SELECT counted FROM import_checkpoints WHERE run_id=? AND source_key=?',[$id,(string)($in['source_key']??'')])->fetchColumn();if((int)$r['total_limit']>0&&(int)$r['processed']>=(int)$r['total_limit']&&!$retryCurrent){$db->commit();response(['ok'=>false,'limit'=>true]);}q('INSERT IGNORE INTO import_quota(account_key,window_start,attempts,next_at) VALUES(?,NOW(),0,NOW())',[$r['account_key']]);$quota=q('SELECT *,CEILING(TIMESTAMPDIFF(MICROSECOND,NOW(6),next_at)/1000000) wait_seconds,TIMESTAMPDIFF(SECOND,window_start,NOW()) elapsed FROM import_quota WHERE account_key=? FOR UPDATE',[$r['account_key']])->fetch();$attempts=(int)$quota['attempts'];if((int)$quota['elapsed']>=3600){$attempts=0;q('UPDATE import_quota SET attempts=0,window_start=NOW() WHERE account_key=?',[$r['account_key']]);}$wait=max(0,(int)$quota['wait_seconds']);if((int)$r['hourly_limit']>0&&$attempts>=(int)$r['hourly_limit'])$wait=max($wait,3600-(int)$quota['elapsed']);if($wait>0){q('UPDATE import_runs SET not_before=DATE_ADD(NOW(),INTERVAL ? SECOND) WHERE id=?',[$wait,$id]);$db->commit();response(['ok'=>false,'wait'=>$wait]);}$used=(int)q('SELECT (SELECT COALESCE(SUM(bytes),0) FROM import_records)+(SELECT COALESCE(SUM(bytes),0) FROM import_versions)+(SELECT COALESCE(SUM(bytes),0) FROM import_media)')->fetchColumn();if(((int)$r['storage_mb']>0&&$used>=(int)$r['storage_mb']*1048576)||disk_free_space($config['storage'])<536870912){q("UPDATE import_runs SET status='space',message='فضای کافی برای ادامه نیست.' WHERE id=?",[$id]);$db->commit();response(['ok'=>false,'stop'=>true]);}$delay=max(1,min(120,(int)($r['delay_seconds']??1)));q('UPDATE import_quota SET attempts=attempts+1,next_at=DATE_ADD(NOW(),INTERVAL ? SECOND) WHERE account_key=?',[$delay,$r['account_key']]);q('UPDATE import_runs SET not_before=DATE_ADD(NOW(),INTERVAL ? SECOND) WHERE id=?',[$delay,$id]);$db->commit();response(['ok'=>true]);}
 if($op==='timeline_save'){
  require_once __DIR__.'/timeline_native.php';
  response(timelineSave($in,$id));
 }
 if($op==='extraction_state'){
  $payload=q('SELECT payload FROM import_records WHERE account_key=? AND source_key=?',
   [$r['account_key'],(string)($in['source_key']??'')])->fetchColumn();
  $old=$payload?json_decode($payload,true,512,JSON_THROW_ON_ERROR):[];
  response(['sections'=>$old['section_status']??[], 'events'=>$old['history_summary']['events']??[]]);
 }
 if($op==='save'){$record=$in['record']??[];$key=$record['source_key']??'';if(importIdentityQuarantined($r['account_key'],$key))response(['ok'=>false,'error'=>'patient_identity_conflict']);if(!preg_match('/^[0-9a-f]{64}$/D',$key))throw new RuntimeException('key');$db->beginTransaction();$r=q('SELECT * FROM import_runs WHERE id=? FOR UPDATE',[$id])->fetch();if($r['status']!=='running'){$db->commit();response(['ok'=>false,'stop'=>true]);}$existing=q('SELECT id,bytes,payload,payload_hash,run_id,source_page,source_row FROM import_records WHERE account_key=? AND source_key=? FOR UPDATE',[$r['account_key'],$key])->fetch();$entry=q('SELECT id,counted,status FROM import_checkpoints WHERE run_id=? AND source_key=? FOR UPDATE',[$id,$key])->fetch();if(!$entry||$entry['status']!==(!empty($in['revisit'])?'incomplete':'pending'))throw new RuntimeException('checkpoint_missing');$retrySame=(bool)$entry['counted'];if((int)$r['total_limit']>0&&(int)$r['processed']>=(int)$r['total_limit']&&!$retrySame){q("UPDATE import_runs SET status='limit',message='سقف آزمایش تکمیل شد؛ رکورد جدید ذخیره نشد.' WHERE id=?",[$id]);$db->commit();response(['ok'=>false,'stop'=>true]);}if(isset($record['section_status'])){
  $old=$existing?json_decode($existing['payload'],true,512,JSON_THROW_ON_ERROR):[];
  $record=mergeImportExtraction($record,$old);
 }
 $payload=json_encode($record,JSON_UNESCAPED_UNICODE|JSON_THROW_ON_ERROR);
 $bytes=strlen($payload);
 if($bytes>1048576)throw new RuntimeException('record_size');
 $used=(int)q('SELECT (SELECT COALESCE(SUM(bytes),0) FROM import_records)+(SELECT COALESCE(SUM(bytes),0) FROM import_versions)+(SELECT COALESCE(SUM(bytes),0) FROM import_media)')->fetchColumn();if((int)$r['storage_mb']>0&&$used+(($existing&&$existing['payload_hash']===hash('sha256',$payload))?0:$bytes)>(int)$r['storage_mb']*1048576){q("UPDATE import_runs SET status='space',message='سقف حجم آرشیو تکمیل شد؛ رکورد جاری ذخیره نشد.' WHERE id=?",[$id]);$db->commit();response(['ok'=>false,'stop'=>true]);}$vals=[$record['page'],$record['row'],mb_substr($record['name']??'',0,255),substr($record['national_id']??'',0,20),substr($record['mobile']??'',0,30),in_array($record['confidence']??'',['national','contact'])?$record['confidence']:'review',$payload,hash('sha256',$payload),$bytes,($record['complete']??false)?'tabs_saved':'partial'];if($existing&&$existing['payload_hash']!==hash('sha256',$payload))q('INSERT INTO import_versions(record_id,payload,bytes) VALUES(?,?,?)',[$existing['id'],$existing['payload'],$existing['bytes']]);if($existing)q('UPDATE import_records SET source_page=?,source_row=?,display_name=?,national_id=?,mobile=?,confidence=?,payload=?,payload_hash=?,bytes=?,completeness=? WHERE id=?',[...$vals,$existing['id']]);else q('INSERT INTO import_records(source_page,source_row,display_name,national_id,mobile,confidence,payload,payload_hash,bytes,completeness,account_key,source_key,run_id) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)',[...$vals,$r['account_key'],$key,$id]);$recordId=$existing?(int)$existing['id']:(int)$db->lastInsertId();persistStructuredRecord($recordId,$record);
$registration=null;if(importPatientAutoEnabled())$registration=importRegisterRecord($recordId,(int)$r['created_by']);$linkedPid=(int)(q('SELECT pid FROM import_records WHERE id=?',[$recordId])->fetchColumn()?:0);if($linkedPid){q("UPDATE inventory_movements SET pid=? WHERE source_record_id=? AND movement_type='historical_usage'",[$linkedPid,$recordId]);importSyncOpeningLedger($linkedPid);importSyncStructuredForms($recordId,$linkedPid);}q('UPDATE import_checkpoints SET counted=1 WHERE id=?',[$entry['id']]);q('UPDATE import_runs SET processed=processed+?,saved=saved+?,duplicates=duplicates+?,message=? WHERE id=?',[$retrySame?0:1,$existing?0:1,($existing&&!$retrySame)?1:0,'رکورد ذخیره شد؛ در انتظار سهمیه بعدی.',$id]);$db->commit();response(['ok'=>true,'duplicate'=>(bool)$existing,'record_id'=>$recordId,'registration'=>$registration]);}
 response(['error'=>'operation']);
}catch(Throwable $ex){if(isset($db)&&$db->inTransaction())$db->rollBack();fwrite(STDERR,'import bridge failed: '.get_class($ex)."\n");exit(1);}
