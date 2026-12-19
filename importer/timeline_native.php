<?php
require_once __DIR__.'/mobile_identity.php';
require_once __DIR__.'/source_id_native.php';
/** Native-only historical writes. The bridge owns a single transaction per patient. */
final class TimelineReview extends RuntimeException {
 public function __construct(string $code,public readonly ?string $diagnostic=null,public readonly ?array $detail=null) {
  parent::__construct($code);
 }
}

function timelineFinanceRequire(bool $condition,string $diagnostic): void {
 if (!$condition) throw new TimelineReview('financial_reconciliation_review',$diagnostic);
}

function timelineRequire(bool $condition, string $code): void {
 if (!$condition) throw new TimelineReview($code);
}
function timelineAppointmentRequire(bool $condition,string $reason,array $event,array $extra=[] ,string $code='appointment_identity_conflict'):void{
 if(!$condition)throw new TimelineReview($code,null,['reason'=>$reason,'section'=>'destination','appointment_code'=>(string)($event['code']??''),'date'=>(string)($event['date']??'')]+$extra);
}
function timelineHash(array $value): string {
 return hash('sha256', json_encode($value, JSON_THROW_ON_ERROR | JSON_UNESCAPED_UNICODE));
}
function timelineLastId(): int { return (int)$GLOBALS['db']->lastInsertId(); }
function timelineDate(string $jalali): string {
 $date=MasihaJalali::fromPersianDate($jalali);
 timelineRequire((bool)$date,'source_date_unconfirmed');
 return $date;
}
function timelineTime(string $value): string {
 timelineRequire((bool)preg_match('/^(?:[01]?\d|2[0-3]):[0-5]\d$/D',$value),'appointment_time_unconfirmed');
 return str_pad($value,5,'0',STR_PAD_LEFT).':00';
}

function timelineAppointmentEnd(array $event,string $start): ?string {
 $sourceEnd=$event['end']??null;
 if (is_string($sourceEnd) && preg_match('/^(?:[01]?\d|2[0-3]):[0-5]\d$/D',$sourceEnd)) {
  $end=substr($start,0,10).' '.timelineTime($sourceEnd);
  if ($end>$start) return $end;
 }
 $duration=$event['duration']??null;
 if ((!is_int($duration) && !is_string($duration)) ||
     !preg_match('/^\d{1,3}$/D',(string)$duration) || (int)$duration<1 || (int)$duration>480) return null;
 return (new DateTimeImmutable($start))->modify('+'.(int)$duration.' minutes')->format('Y-m-d H:i:s');
}

function timelinePatient(array $identity, array $run,array $route): array {
 $key=$identity['source_key'];
 $record=$route['record'];
 $patient=$route['patient'];
 $profile=$identity['profile'];
 $name=trim($identity['name']);
 $national=$identity['national_id'];
 $mobile=$identity['mobile'];
 $pid=(int)($patient['pid']??0);
 if ($pid) {
  timelineRequire(importPatientNameMatches($name,$patient),'patient_identity_conflict');
  $other=q('SELECT id FROM import_records WHERE account_key=? AND pid=? AND source_key<>? LIMIT 1',[$run['account_key'],$pid,$key])->fetchColumn();
  timelineRequire(!$other,'patient_identity_conflict');
 } else {
  [$first,$last]=importPatientNameParts($name);
  q("INSERT INTO patients(fname,lname,phone_cell,national_id,address,notes,created_by) VALUES(?,?,?,?,'','',?)",
      [$first,$last,$mobile,$national?:null,$run['created_by']]);
  $pid=timelineLastId();
  q('INSERT INTO audit(actor,action,entity) VALUES(?,?,?)',[(int)$run['created_by'],'import_patient_created_native',$pid]);
 }
 // Fill verified fields while preserving values recorded in the native chart.
 $profile['full_name']='';
 // The second source contact is not an identity key or OTP recipient.
 $secondary=(string)($profile['mobile_secondary']??'');
 if($secondary!==''){
  timelineRequire(MasihaOtp::mobile($secondary)===$secondary && $secondary!==$mobile,'patient_identity_conflict');
  q('UPDATE patients SET phone_cell_secondary=? WHERE pid=?',[$secondary,$pid]);
 }
 unset($profile['mobile_secondary']);
 $columns=['mobile'=>'phone_cell','birth_jalali'=>'DOB','source_registered_jalali'=>'source_registered_date',
           'clinic_registered_jalali'=>'clinic_registered_date'];
 foreach ($profile as $field=>$value) {
  if (!empty($patient[$columns[$field]??$field])) unset($profile[$field]);
 }
 importApplyProfileArrayToPatient($pid,$profile,(int)$run['created_by']);
 if ($record) {
  $recordId=(int)$record['id'];
  q('UPDATE import_records SET pid=? WHERE id=?',[$pid,$recordId]);
 } else {
  q("INSERT INTO import_records(account_key,source_key,run_id,source_page,source_row,display_name,national_id,mobile,confidence,pid,payload,payload_hash,bytes,completeness)
     VALUES(?,?,?,?,?,?,?,?,?,?,'{}',?,0,'native')",
    [$run['account_key'],$key,$run['id'],$identity['page'],$identity['row'],$name,$national,$mobile??'',
     $national?'national':'contact',$pid,hash('sha256','{}')]);
  $recordId=timelineLastId();
 }
 $newRecord=!$record || (int)($record['run_id']??0)===(int)$run['id'];
 return [$recordId,$pid,$newRecord];
}

function timelineService(string $name): array {
 $name=trim($name);
 timelineRequire($name!=='' && mb_strlen($name)<=160,'service_mapping_review');
 $key=importSourceKey($name);
 $sourceId=importCatalogId('import_source_services',$name);
 $mapped=q("SELECT DISTINCT s.id FROM import_source_services src
     JOIN import_source_service_map m ON m.source_service_id=src.id JOIN services s ON s.id=m.service_id
     WHERE src.normalized_key=? AND s.deleted=0",[$key])->fetchAll();
 $choices=$mapped?:q("SELECT id FROM services WHERE name=? AND deleted=0",[$name])->fetchAll();
 if(!$choices){
  $choices=array_values(array_filter(q("SELECT id,name FROM services WHERE deleted=0")->fetchAll(),
     fn($s)=>importSourceKey($s['name'])===$key));
 }
 timelineRequire(count($choices)<=1,'service_mapping_review');
 if(!$choices){
  $category=(int)q("SELECT id FROM service_categories WHERE name='بقراط - واردشده' AND deleted=0 ORDER BY id LIMIT 1")->fetchColumn();
  if(!$category){q("INSERT INTO service_categories(name,active,deleted) VALUES('بقراط - واردشده',1,0)");$category=timelineLastId();}
  // Historical amounts stay on session items; no inferred current tariff or duration.
  q("INSERT INTO services(name,price,active,category_id,deleted) VALUES(?,0,0,?,0)",[$name,$category]);
  $choices=[['id'=>timelineLastId()]];
 }
 q("INSERT INTO import_source_service_map(source_service_id,service_id,mapping_mode) VALUES(?,?,'auto')
    ON DUPLICATE KEY UPDATE source_service_id=VALUES(source_service_id)",[$sourceId,$choices[0]['id']]);
 return $choices[0];
}

function timelineEpisode(int $pid,string $date,int $actor): int {
 // The native container requires a count. Each historical container is scoped to one occurrence.
 q("INSERT INTO physio_episodes(pid,diagnosis,body_region,assessment,goals,precautions,exercises,planned_sessions,status,created_by,created_at)
    VALUES(?,'','','','','','',1,'completed',?,?)",[$pid,$actor,$date]);
 return timelineLastId();
}

function timelineAppointmentStatus(string $label):string{
 $label=trim($label);$normalized=preg_replace('/[\s\x{200C}\x{200D}]+/u',' ',str_replace(['ي','ك'],['ی','ک'],$label));
 $standard=match($normalized){
  'ویزیت شده'=>'done','غایب در مطب'=>'absent','کنسل شده','لغو شده'=>'cancelled',
  'رزرو شده'=>'scheduled',default=>''
 };
 if($standard!=='')return $standard;
 if($label==='')return '';
 // Only a short explicit status label is admissible. Missing status is never
 // guessed from payment, date, notes or presence of an appointment.
 timelineRequire(mb_strlen($label)<=80 && preg_match('/\p{L}/u',$label)===1 &&
  preg_match('/^[\p{L}\p{M}\p{N}\p{Zs}\x{200C}\x{200D}()،,.\-–—_\/]+$/uD',$label)===1,'appointment_status_unconfirmed');
 $code='bg_'.substr(hash('sha256',$normalized),0,16);$key='boghrat_appt_status_'.$code;
 q('INSERT IGNORE INTO settings(`key`,value) VALUES(?,?)',[$key,$label]);
 $stored=setting($key,'');
 $storedNormalized=preg_replace('/[\s\x{200C}\x{200D}]+/u',' ',str_replace(['ي','ك'],['ی','ک'],trim($stored)));
 timelineRequire($storedNormalized===$normalized,'appointment_status_unconfirmed');
 return $code;
}

function timelineHistoryReview(string $account,int $pid,string $code): array|false {
 $scoped=hash('sha256',json_encode([$account,$code,$pid],JSON_THROW_ON_ERROR));
 $legacy=hash('sha256',json_encode([$account,$code],JSON_THROW_ON_ERROR));
 return q('SELECT pid,decision,session_id FROM visit_history_links WHERE pid=? AND source_hash IN (?,?)
           ORDER BY source_hash=? DESC LIMIT 1 FOR UPDATE',[$pid,$scoped,$legacy,$scoped])->fetch();
}

function timelinePractitionerKey(string $name):string {
 $name=trim(preg_replace('/[\s\x{200C}]+/u',' ',str_replace(['ي','ك'],['ی','ک'],$name)));
 return mb_strtolower(preg_replace('/^(?:(?:آقای|خانم|آقا|دکتر) )+/u','',$name));
}

// Source-ID mode has already bound the patient and source account before
// timelineSession runs. The installed worker opts into historical catalog
// bootstrap; other callers and legacy imports remain review-only by default.
function timelineBootstrapCatalogEnabled(int $runId):bool {
 return getenv('MASIHA_BOOTSTRAP_SOURCE_CATALOG')==='1' && sourceIdMode($runId);
}

function timelinePractitioner(string $name,bool $createHistorical=false,string $sourceRole=''):int {
 $name=trim($name);
 if($name===''){
  timelineRequire($createHistorical,'appointment_practitioner_unconfirmed');
  $name='نامشخص (ورودی بقراط)';
 }
 timelineRequire(mb_strlen($name)<=160 && !preg_match('/[\p{Cc}]/u',$name),'appointment_practitioner_unconfirmed');
 $key=timelinePractitionerKey($name);
 timelineRequire($key!=='','appointment_practitioner_unconfirmed');
 $explicit=[];
 foreach(q("SELECT s.id,src.source_name FROM import_source_practitioner_map m
      JOIN import_source_practitioners src ON src.id=m.source_practitioner_id
      JOIN staff s ON s.id=m.staff_id WHERE s.role='therapist' AND s.deleted=0")->fetchAll() as $row)
  if(timelinePractitionerKey($row['source_name'])===$key)$explicit[(int)$row['id']]=true;
 if(count($explicit)===1)return (int)array_key_first($explicit);
 $matches=[];
 // Do not silently attach a source doctor to a Masiha therapist account just
 // because the display names happen to match. An explicit operator mapping
 // above is honored; otherwise create a disabled placeholder for doctors.
 if(!$explicit && $sourceRole!=='doctor'){
  foreach(q("SELECT id,name FROM staff WHERE role='therapist' AND deleted=0")->fetchAll() as $row)
   if(timelinePractitionerKey($row['name'])===$key)$matches[(int)$row['id']]=true;
 }
 if(count($matches)===1)return (int)array_key_first($matches);
 if(!$createHistorical)
  throw new TimelineReview('practitioner_mapping_review',null,
   ['reason'=>$explicit||$matches?'ambiguous_practitioner_mapping':'unmapped_practitioner',
    'stage'=>'practitioner_mapping','section'=>'destination','card_type'=>'appointment','candidate_count'=>count($explicit?:$matches)]);

 // Source doctor/therapist roles are kept on the appointment identity row.
 // This internal staff row is only a disabled placeholder until an operator
 // assigns a real Masiha user; it is never an active login.
 $sourceId=importCatalogId('import_source_practitioners',$name);
 timelineRequire($sourceId>0,'appointment_practitioner_unconfirmed');
 $mapped=q('SELECT s.id,s.role,s.deleted FROM import_source_practitioner_map m
      LEFT JOIN staff s ON s.id=m.staff_id WHERE m.source_practitioner_id=?',[$sourceId])->fetch();
 if($mapped && $mapped['role']==='therapist' && !(int)$mapped['deleted'])return (int)$mapped['id'];

 $username='boghrat_hist_'.substr(hash('sha256',$key),0,48);
 $existing=q("SELECT id FROM staff WHERE username=? AND role='therapist' AND deleted=0",[$username])->fetchColumn();
 if($existing)return (int)$existing;
 if(q('SELECT id FROM staff WHERE username=?',[$username])->fetchColumn()){
  $username='boghrat_hist_'.substr(hash('sha256',$key.'|'.$sourceId),0,48);
  $existing=q("SELECT id FROM staff WHERE username=? AND role='therapist' AND deleted=0",[$username])->fetchColumn();
  if($existing)return (int)$existing;
  timelineRequire(!q('SELECT id FROM staff WHERE username=?',[$username])->fetchColumn(),'practitioner_placeholder_conflict');
 }
 q("INSERT INTO staff(username,name,password_hash,role,active,deleted)
    VALUES(?,?,?,'therapist',0,0)",[$username,$name,password_hash(bin2hex(random_bytes(32)),PASSWORD_DEFAULT)]);
 $staffId=timelineLastId();
 q('INSERT INTO staff_permissions(staff_id,permissions) VALUES(?,?)',
   [$staffId,json_encode(defaultsFor(''),JSON_UNESCAPED_UNICODE|JSON_THROW_ON_ERROR)]);
 // Never replace an existing operator mapping to a different role.
 if(!$mapped)
  q("INSERT INTO import_source_practitioner_map(source_practitioner_id,staff_id,mapping_mode)
     VALUES(?,?,'auto')",[$sourceId,$staffId]);
 return $staffId;
}

function timelineClinic(array $run,string $clinicName,bool $createHistorical):int {
 $clinics=q('SELECT c.id FROM boghrat_timeline_clinics m JOIN clinics c ON c.id=m.clinic_id WHERE m.account_key=?',
   [$run['account_key']])->fetchAll(PDO::FETCH_COLUMN);
 if(count($clinics)===1)return (int)$clinics[0];
 $exact=$clinicName!==''?q('SELECT id FROM clinics WHERE name=?',[$clinicName])->fetchAll(PDO::FETCH_COLUMN):[];
 if(count($exact)===1)return (int)$exact[0];
 // Clinic identity is descriptive metadata, not a prerequisite for importing
 // a verified patient visit. Keep the existing default clinic until an
 // operator chooses the desired destination later.
 $default=q('SELECT id FROM clinics WHERE id=1 AND active=1')->fetchColumn();
 if(!$default)$default=q('SELECT id FROM clinics WHERE active=1 ORDER BY id LIMIT 1')->fetchColumn();
 if(!$default)$default=q('SELECT id FROM clinics WHERE id=1')->fetchColumn();
 if(!$default)$default=q('SELECT id FROM clinics ORDER BY id LIMIT 1')->fetchColumn();
 timelineRequire((bool)$default,'clinic_default_missing');
 return (int)$default;
}

function timelineSession(array $event,int $recordId,int $pid,array $run,string $clinicName): array {
 $code=(string)$event['code'];
 timelineAppointmentRequire(preg_match('/^\d{1,40}$/D',$code)===1,'invalid_code',$event);
 $date=timelineDate($event['date']);
 $status=timelineAppointmentStatus((string)($event['status']??''));

 $map=q('SELECT record_id,session_id,source_date,source_practitioner,source_practitioner_role FROM boghrat_appointment_identity WHERE account_key=? AND pid=? AND appointment_code=? FOR UPDATE',
        [$run['account_key'],$pid,$code])->fetch();
 $review=timelineHistoryReview($run['account_key'],$pid,$code);
 $practitioner=trim((string)($event['practitioner']??''));
 $rawRole=trim((string)($event['practitioner_role']??''));
 // Preserve the known source role as metadata only. An absent, unfamiliar or
 // changing role never prevents importing the appointment.
 $role=in_array($rawRole,['doctor','therapist'],true)?$rawRole:'';
 timelineRequire(mb_strlen($practitioner)<=255,'appointment_practitioner_unconfirmed');
 $bootstrap=timelineBootstrapCatalogEnabled((int)$run['id']);
 if(!empty($map['source_practitioner']) && $practitioner!=='')
  timelineAppointmentRequire(timelinePractitionerKey($map['source_practitioner'])===timelinePractitionerKey($practitioner),
   'appointment_field_mismatch',$event,['field'=>'practitioner'],'appointment_evidence_conflict');
 if ($map) {timelineAppointmentRequire((int)$map['record_id']===$recordId,'mapped_record_mismatch',$event);timelineAppointmentRequire($map['source_date']===$date,'mapped_date_mismatch',$event,['previous_date'=>$map['source_date']]);}
 $existing=(int)($map['session_id']??((($review['decision']??'')==='native')?$review['session_id']:0));
 if ($existing) {
  $session=q('SELECT s.*,e.pid FROM physio_sessions s JOIN physio_episodes e ON e.id=s.episode_id WHERE s.id=? FOR UPDATE',[$existing])->fetch();
  timelineAppointmentRequire((bool)$session,'mapped_session_missing',$event);
  timelineAppointmentRequire((int)$session['pid']===$pid,'mapped_session_owner_mismatch',$event);
  if($practitioner!=='' && empty($map['source_practitioner']))
   timelineAppointmentRequire((int)$session['therapist_id']===timelinePractitioner($practitioner,$bootstrap,$role),
    'appointment_field_mismatch',$event,['field'=>'practitioner'],'appointment_evidence_conflict');
  timelineAppointmentRequire(substr($session['starts_at'],0,10)===$date,'mapped_date_mismatch',$event,['previous_date'=>substr($session['starts_at'],0,10)]);
  if (!empty($event['time'])) timelineRequire(substr($session['starts_at'],11)===timelineTime($event['time']),'appointment_evidence_conflict');
  if ($status!=='' && $session['status']!==$status) {
   // A mutable status is not appointment identity. Only replay a verified
   // source mapping. Preserve locally managed visits and their event history.
   $workflow=q('SELECT state,version FROM visit_workflows WHERE session_id=? FOR UPDATE',[$existing])->fetch();
   timelineAppointmentRequire($map && empty($session['turn_updated_at']) &&
    ($session['turn_state']??'none')==='none' && (!$workflow || !q("SELECT 1 FROM visit_events WHERE session_id=? AND event_type NOT IN ('legacy_snapshot','source_status_sync') LIMIT 1",[$existing])->fetchColumn()),
    'local_status_review',$event,['field'=>'status'],'appointment_evidence_conflict');
   $previous=$session['status'];
   q('UPDATE physio_sessions SET status=? WHERE id=? AND status=?',[$status,$existing,$previous]);
   $session['status']=$status;
   if ($workflow) {
    $next=match($status){'done'=>'visited',default=>$status};
    if ($next!==$workflow['state']) {
     q('UPDATE visit_workflows SET state=?,version=version+1,updated_at=NOW() WHERE session_id=?',[$next,$existing]);
     q("INSERT INTO visit_events(session_id,version,event_type,from_state,to_state,actor_id,source,details)
        VALUES(?,?,?,?,?,0,'boghrat',?)",[$existing,(int)$workflow['version']+1,'source_status_sync',$workflow['state'],$next,
        json_encode(['timestamps_known'=>false],JSON_THROW_ON_ERROR)]);
    }
   }
   q("INSERT INTO import_events(run_id,code,page_no,row_no,error_detail) VALUES(?,'appointment_status_synced',?,?,?)",
    [$run['id'],$run['page_no']??0,$run['row_no']??0,json_encode(['from'=>$previous,'to'=>$status],JSON_THROW_ON_ERROR)]);
  }
  if ($session['ends_at']===null && ($end=timelineAppointmentEnd($event,$session['starts_at']))!==null) {
   q('UPDATE physio_sessions SET ends_at=? WHERE id=? AND ends_at IS NULL',[$end,$existing]);
   $session['ends_at']=$end;
  }
 } else {
  timelineAppointmentRequire(!$review || $review['decision']!=='exclude','review_excluded',$event);
  timelineRequire($status!=='','appointment_status_unconfirmed');
  // An unmapped same-day native session requires a reviewed source-code link.
  $unmapped=q('SELECT s.id FROM physio_sessions s JOIN physio_episodes e ON e.id=s.episode_id
     LEFT JOIN boghrat_appointment_identity m ON m.session_id=s.id
     WHERE e.pid=? AND s.starts_at>=? AND s.starts_at<DATE_ADD(?,INTERVAL 1 DAY) AND m.session_id IS NULL LIMIT 1 FOR UPDATE',
     [$pid,$date,$date])->fetchColumn();
  timelineRequire(!$unmapped,'appointment_mapping_review');
  $start=$date.' '.timelineTime($event['time']??'');
  $staffId=timelinePractitioner($practitioner,$bootstrap,$role);
  $clinicId=timelineClinic($run,$clinicName,$bootstrap);
  $items=$event['service_items']??[];
  $service=count($items)===1?timelineService($items[0]['name']):null;
  $end=timelineAppointmentEnd($event,$start);
  $episode=timelineEpisode($pid,$start,(int)$run['created_by']);
  $prices=array_column($items,'amount_toman');
  $price=count($prices)===count($items) && !in_array(null,$prices,true)?array_sum($prices):0;
  q("INSERT INTO physio_sessions(episode_id,therapist_id,starts_at,ends_at,room,status,treatment,notes,created_by,clinic_id,service_id,price_snapshot)
     VALUES(?,?,?,?,'',?,'',?,?,?,?,?)",[$episode,$staffId,$start,$end,$status,(string)($event['notes']??''),
     $run['created_by'],$clinicId,$service['id']??null,max(0,$price)]);
  $existing=timelineLastId();
  $session=['id'=>$existing,'episode_id'=>$episode,'starts_at'=>$start];
 }
 if (!$map) {
  timelineAppointmentRequire(!q('SELECT 1 FROM boghrat_appointment_identity WHERE session_id=?',[$existing])->fetchColumn(),'session_already_mapped',$event);
  q('INSERT INTO boghrat_appointment_identity(account_key,pid,appointment_code,record_id,session_id,source_date,source_practitioner,source_practitioner_role) VALUES(?,?,?,?,?,?,?,?)',
    [$run['account_key'],$pid,$code,$recordId,$existing,$date,$practitioner?:null,$role?:null]);
 }elseif(($practitioner!=='' && empty($map['source_practitioner'])) ||
          ($role!=='' && empty($map['source_practitioner_role']))){
  q("UPDATE boghrat_appointment_identity
     SET source_practitioner=COALESCE(NULLIF(source_practitioner,''),?),
         source_practitioner_role=COALESCE(?,source_practitioner_role)
     WHERE session_id=?",[$practitioner?:null,$role?:null,$existing]);
 }
 return $session;
}

function timelineInventoryItem(array $item): int {
 $name=trim((string)($item['name']??''));
 $quantity=$item['quantity']??null;
 if($name==='' || mb_strlen($name)>255)
  throw new TimelineReview('goods_mapping_review',null,['reason'=>'goods_name_unconfirmed','stage'=>'record']);
 if(!is_numeric($quantity) || (float)$quantity<=0 || (float)$quantity>99999999999)
  throw new TimelineReview('goods_mapping_review',null,['reason'=>'goods_quantity_unconfirmed','stage'=>'record']);
 $key=importSourceKey($name);
 $sourceId=importCatalogId('import_source_goods',$name);
 // Prefer the mapped source catalog; verify a name match cannot point to a
 // different source item. Historical imports never set an inferred retail price.
 $mapped=q("SELECT DISTINCT i.id,i.source_good_id FROM inventory_items i
     JOIN import_source_goods g ON g.id=i.source_good_id
     WHERE g.normalized_key=? FOR UPDATE",[$key])->fetchAll();
 $named=q('SELECT id,source_good_id FROM inventory_items WHERE name=? FOR UPDATE',[$name])->fetchAll();
 $choices=[];
 foreach([...$mapped,...$named] as $choice)$choices[(int)$choice['id']]=$choice;
 if(!$choices){
  foreach(q('SELECT id,name,source_good_id FROM inventory_items')->fetchAll() as $choice)
   if(importSourceKey($choice['name'])===$key)$choices[(int)$choice['id']]=$choice;
 }
 if(count($choices)>1)
  throw new TimelineReview('goods_mapping_review',null,['reason'=>'goods_catalog_ambiguous','stage'=>'record','candidate_count'=>count($choices)]);
 if(!$choices){
  q("INSERT INTO inventory_items(name,unit,sale_price_toman,active,source_good_id) VALUES(?,'عدد',0,1,?)",[$name,$sourceId]);
  return timelineLastId();
 }
 $choice=reset($choices);
 $id=(int)$choice['id'];
 if($choice['source_good_id']){
  $mappedKey=q('SELECT normalized_key FROM import_source_goods WHERE id=?',[$choice['source_good_id']])->fetchColumn();
  if($mappedKey!==$key)
   throw new TimelineReview('goods_mapping_review',null,['reason'=>'goods_source_mapping_conflict','stage'=>'record']);
 }else q('UPDATE inventory_items SET source_good_id=? WHERE id=? AND source_good_id IS NULL',[$sourceId,$id]);
 return $id;
}

function timelineGoodsSaleAssociation(array $sale,array $sessions): array {
 $sourceCode=(string)($sale['appointment_code']??'');
 $code=$sourceCode;
 $session=$sessions[$code]??null;
 if($code!=='')
  timelineRequire((bool)$session,'goods_sale_appointment_unconfirmed');
 else foreach($sessions as $candidateCode=>$candidate){
  if($session===null || [$candidate['starts_at'],(int)$candidate['id']]>[$session['starts_at'],(int)$session['id']]){
   $session=$candidate;
   $code=(string)$candidateCode;
  }
 }
 $rawDate=trim((string)($sale['date_jalali']??''));
 $date=$rawDate!==''?MasihaJalali::fromPersianDate($rawDate):null;
 if($rawDate!=='')timelineRequire((bool)$date,'goods_sale_date_unconfirmed');
 return [$code,$session,$date,$sourceCode];
}

function timelineStandaloneGoods(array $sales,array $sessions,int $recordId,int $pid):void{
 $counts=[];
 foreach($sales as $sale){
  [$code,$session,$date,$sourceCode]=timelineGoodsSaleAssociation($sale,$sessions);
  foreach($sale['goods_items']??[] as $item){
   $id=timelineInventoryItem($item);
   $qty=(float)$item['quantity'];$amount=$item['amount_toman']??null;
   timelineRequire($amount===null || (is_int($amount)&&$amount>=0),'goods_amount_unconfirmed');
   $base=timelineHash([$recordId,'standalone_goods',$sourceCode,$date,$id,$qty,$amount]);
   $request=substr(timelineHash([$base,$counts[$base]=($counts[$base]??0)+1]),0,32);
   $old=q("SELECT id,pid,session_id,appointment_code,quantity_delta,total_toman,occurred_on,affects_stock FROM inventory_movements WHERE request_key=? FOR UPDATE",[$request])->fetch();
   if($old){
    timelineRequire((int)$old['pid']===$pid && (int)$old['session_id']===(int)($session['id']??0) &&
     $old['appointment_code']===$code && (float)$old['quantity_delta']===-$qty &&
     ($old['total_toman']===null?null:(int)$old['total_toman'])===$amount &&
     $old['occurred_on']===$date && !(int)$old['affects_stock'],'goods_reconciliation_review');
    continue;
   }
   q("INSERT INTO inventory_movements(item_id,pid,session_id,source_record_id,appointment_code,movement_type,
     quantity_delta,total_toman,occurred_on,affects_stock,request_key,note)
     VALUES(?,?,?,?,?,'historical_usage',?,?,?,0,?,?)",[$id,$pid,$session['id']??null,$recordId,$code,-$qty,$amount,$date,$request,
       $sourceCode!==''?'فروش کالا با کد نوبت منبع':($session?'فروش بدون نوبت؛ انتساب به آخرین نوبت':'فروش مستقل بدون نوبت')]);
  }
 }
}

function timelineItems(array $event,array $session,int $recordId,int $pid): void {
 $date=substr($session['starts_at'],0,10);
 $id=(int)$session['id'];
 $counts=[];
 foreach ($event['service_items']??[] as $item) {
  $service=timelineService($item['name']);
  $base=timelineHash([(int)$service['id'],$item['amount_toman']??null]);
  $key=timelineHash([$base,$counts[$base]=($counts[$base]??0)+1]);
  q('INSERT INTO physio_session_services(session_id,item_key,service_id,amount_toman) VALUES(?,?,?,?)
     ON DUPLICATE KEY UPDATE item_key=VALUES(item_key)',[$id,$key,$service['id'],$item['amount_toman']??null]);
 }
 foreach ($event['goods_items']??[] as $item) {
  $itemId=timelineInventoryItem($item);
  $amount=$item['amount_toman']??null;
  timelineRequire($amount===null || (is_int($amount)&&$amount>=0),'goods_amount_unconfirmed');
  $legacy=q("SELECT id,session_id,quantity_delta,total_toman,occurred_on,affects_stock FROM inventory_movements
     WHERE source_record_id=? AND appointment_code=? AND item_id=? AND movement_type='historical_usage' ORDER BY id FOR UPDATE",
     [$recordId,$event['code'],$itemId])->fetchAll();
  $itemIdentity='goods:'.$itemId;
  $position=$counts[$itemIdentity]??0;
  $counts[$itemIdentity]=$position+1;
  $native=q("SELECT m.quantity_delta,m.total_toman,m.occurred_on
     FROM inventory_movements m WHERE m.session_id=? AND m.item_id=? AND m.movement_type<>'historical_usage'
      AND m.quantity_delta<0 AND m.reversal_of IS NULL AND NOT EXISTS (
       SELECT 1 FROM inventory_movements reverse_m WHERE reverse_m.reversal_of=m.id)
     ORDER BY m.id FOR UPDATE",[$id,$itemId])->fetchAll();
  if ($native) {
   timelineRequire(!$legacy && count($native)===1 && !$position &&
     $native[0]['occurred_on']===$date && (float)$native[0]['quantity_delta']===-(float)$item['quantity'] &&
     ($amount===null || ($native[0]['total_toman']!==null && (int)$native[0]['total_toman']===$amount)),
     'goods_reconciliation_review');
   continue;
  }
  if (isset($legacy[$position])) {
   $old=$legacy[$position];
   timelineRequire((!$old['session_id']||(int)$old['session_id']===$id) && !(int)$old['affects_stock'] &&
      (float)$old['quantity_delta']===-(float)$item['quantity'] && $old['occurred_on']===$date &&
      ($amount===null || ($old['total_toman']!==null && (int)$old['total_toman']===$amount)),'goods_reconciliation_review');
   if (!$old['session_id']) q('UPDATE inventory_movements SET session_id=? WHERE id=?',[$id,$old['id']]);
   continue;
  }
  $request=substr(timelineHash([$recordId,$event['code'],$itemIdentity,$position]),0,32);
  $old=q('SELECT id FROM inventory_movements WHERE request_key=? FOR UPDATE',[$request])->fetchColumn();
  if (!$old) q("INSERT INTO inventory_movements(item_id,pid,session_id,source_record_id,appointment_code,movement_type,
    quantity_delta,total_toman,occurred_on,affects_stock,request_key)
    VALUES(?,?,?,?,?,'historical_usage',?,?,?,0,?)",[$itemId,$pid,$id,$recordId,$event['code'],-$item['quantity'],$amount,$date,$request]);
 }
}

// Allow new source appointments, without changing or removing an existing
// mapped appointment's items. Compare actual stored multisets rather than
// rejecting every new source hash. Native/stock-affecting movements remain protected.
function timelineItemMultiset(array $items):array {
 $counts=[];
 foreach($items as $item){$key=timelineHash($item);$counts[$key]=($counts[$key]??0)+1;}
 ksort($counts,SORT_STRING);
 return $counts;
}

function timelineDuplicateGoodsPlan(array $groups):array {
 $plan=[];$used=[];
 foreach($groups as $code=>$group){
  if(timelineItemMultiset($group['expected'])===timelineItemMultiset($group['stored']))continue;
  $matches=[];
  if(!$group['expected'] && $group['stored'] && $group['safe']){
   foreach($groups as $otherCode=>$other){
    if((string)$otherCode===(string)$code)continue;
    if($other['expected'] && $other['safe'] &&
       timelineItemMultiset($other['expected'])===timelineItemMultiset($group['stored']) &&
       timelineItemMultiset($other['stored'])===timelineItemMultiset($other['expected']))$matches[]=$otherCode;
   }
  }
  timelineAppointmentRequire(count($matches)===1 && !isset($used[$matches[0]??'']),'existing_goods_mismatch',$group['event'],
      ['source_count'=>count($group['expected']),'existing_count'=>count($group['stored'])],'appointment_items_reconciliation_review');
  $other=$groups[$matches[0]];
  $used[$matches[0]]=true;
  foreach($group['rows'] as $row)$plan[]=['row'=>$row,'retained_session_id'=>$other['session_id']];
 }
 return $plan;
}

function timelineApplyDuplicateGoodsPlan(array $plan,int $recordId,int $pid,int $actor):void {
 foreach($plan as $entry){
  $old=$entry['row'];
  // Audit the exact imported occurrence inside the same transaction. No priced,
  // stock-affecting, manually entered, reversed or unmatched rows are removed.
  $deleted=q("DELETE FROM inventory_movements WHERE id=? AND source_record_id=? AND pid=? AND session_id=?
     AND appointment_code=? AND movement_type='historical_usage' AND affects_stock=0 AND total_toman IS NULL
     AND unit_price_toman IS NULL AND reversal_of IS NULL AND request_key=?",
     [(int)$old['id'],$recordId,$pid,(int)$old['session_id'],$old['appointment_code'],$old['request_key']]);
  timelineRequire($deleted->rowCount()===1,'goods_reconciliation_review');
  q("INSERT INTO billing_events(entity_type,entity_id,action,actor_id,reason,details) VALUES('inventory_movement',?,'import_duplicate_reconciled',?,'تطبیق قلم تاریخی تکراری بقراط بدون اثر انبار یا مبلغ',?)",
     [(int)$old['id'],$actor,json_encode(['removed'=>$old,'retained_session_id'=>$entry['retained_session_id']],JSON_THROW_ON_ERROR|JSON_UNESCAPED_UNICODE)]);
 }
}

function timelineAssertReplayItems(array $appointments,array $goodsSales,int $recordId,int $pid):array{
 timelineRequire(!$goodsSales,'appointment_items_reconciliation_review');
 $source=[];
 foreach($appointments as $event)$source[(string)$event['code']]=$event;
 $mapped=q('SELECT appointment_code,session_id,pid,source_date FROM boghrat_appointment_identity WHERE record_id=? FOR UPDATE',[$recordId])->fetchAll();
 $mappedSessions=[];$goodsGroups=[];
 foreach($mapped as $row){
  $code=(string)$row['appointment_code'];$id=(int)$row['session_id'];
  timelineRequire((int)$row['pid']===$pid && isset($source[$code]),'appointment_items_reconciliation_review');
  $mappedSessions[$id]=true;
  $event=$source[$code];
  $expected=[];
  foreach($event['service_items']??[] as $item)$expected[]=[(int)timelineService($item['name'])['id'],$item['amount_toman']??null];
  $stored=[];
  foreach(q('SELECT service_id,amount_toman FROM physio_session_services WHERE session_id=? FOR UPDATE',[$id])->fetchAll() as $item)
   $stored[]=[(int)$item['service_id'],$item['amount_toman']===null?null:(int)$item['amount_toman']];
  // An empty previously imported service list can receive the verified source
  // items; never overwrite existing amounts or remove a manually changed service.
  $servicesMatch=timelineItemMultiset($expected)===timelineItemMultiset($stored);
  $sourceOnlyServices=$expected && !$stored && !q("SELECT 1 FROM visit_history_links WHERE session_id=? AND decision='native' LIMIT 1",[$id])->fetchColumn();
  timelineAppointmentRequire($servicesMatch || $sourceOnlyServices,'existing_services_mismatch',$event,['source_count'=>count($expected),'existing_count'=>count($stored)],'appointment_items_reconciliation_review');
  $expected=[];
  foreach($event['goods_items']??[] as $item)$expected[]=[timelineInventoryItem($item),(float)$item['quantity'],$item['amount_toman']??null];
  $stored=[];$rows=[];$safe=true;
  foreach(q("SELECT m.* FROM inventory_movements m
     WHERE session_id=? AND quantity_delta<0 AND reversal_of IS NULL AND NOT EXISTS
       (SELECT 1 FROM inventory_movements r WHERE r.reversal_of=m.id) FOR UPDATE",[$id])->fetchAll() as $item){
   if($item['movement_type']==='historical_usage')
    timelineRequire((int)$item['source_record_id']===$recordId && !(int)$item['affects_stock'],'goods_reconciliation_review');
   $stored[]=[(int)$item['item_id'],-(float)$item['quantity_delta'],$item['total_toman']===null?null:(int)$item['total_toman']];
   $rows[]=$item;
   $safe=$safe && $item['movement_type']==='historical_usage' && (int)$item['source_record_id']===$recordId &&
      (int)$item['pid']===$pid && (int)$item['session_id']===$id && $item['appointment_code']===$code &&
      $item['occurred_on']===$row['source_date'] && !(int)$item['affects_stock'] &&
      $item['total_toman']===null && $item['unit_price_toman']===null && $item['reversal_of']===null &&
      preg_match('/^[a-f0-9]{32}$/D',(string)$item['request_key'])===1;
  }
  $goodsGroups[$code]=['expected'=>$expected,'stored'=>$stored,'rows'=>$rows,'safe'=>$safe,'event'=>$event,'session_id'=>$id];
 }
 // A standalone or unmapped historical movement needs its own reconciliation.
 foreach(q("SELECT session_id,affects_stock,movement_type FROM inventory_movements WHERE source_record_id=? FOR UPDATE",[$recordId])->fetchAll() as $item)
  timelineRequire(isset($mappedSessions[(int)$item['session_id']]) && !(int)$item['affects_stock'] && $item['movement_type']==='historical_usage','appointment_items_reconciliation_review');
 return timelineDuplicateGoodsPlan($goodsGroups);
}

function timelineFinance(array $transactions,array $snapshot,array $sessions,int $pid,int $recordId,int $actor,array $events=[],bool $allowAppend=false): string {
 $postings=[];$totals=['service_charge'=>0,'discount'=>0,'payment'=>0,'refund'=>0];
 foreach ($transactions as $tx) {
  if (!empty($tx['is_snapshot'])) continue;
  $type=$tx['type'];
  $amount=$tx['amount_toman'];
  timelineFinanceRequire(array_key_exists($type,$totals) && is_int($amount) && $amount>=0,'finance_transaction_shape');
  if (!$amount) continue;
  $rawDate=trim((string)($tx['date_jalali']??''));
  $code=(string)($tx['appointment_code']??'');
  $date=$rawDate!==''?MasihaJalali::fromPersianDate($rawDate):null;
  if($type==='discount' && $code==='' && $rawDate===''){
   // An actually undated independent discount goes to the latest verified
   // appointment. Never invent a date when there is no unique latest visit.
   $latest=[];
   foreach($sessions as $candidate=>$visit){
    $stamp=(string)($visit['starts_at']??'');
    if($stamp!=='')$latest[(string)$candidate]=$stamp;
   }
   timelineFinanceRequire((bool)$latest,'finance_discount_no_appointment');
   $max=max($latest);
   $matches=array_keys(array_filter($latest,fn($stamp)=>$stamp===$max));
   timelineFinanceRequire(count($matches)===1,'finance_discount_latest_ambiguous');
   $code=(string)$matches[0];
   $date=substr($max,0,10);
  }
  timelineFinanceRequire((bool)$date,'finance_transaction_date');
  $goodsSale=($tx['goods_sale']??false)===true && $type==='service_charge';
  if($goodsSale){
   [$code,$session,$saleDate]=timelineGoodsSaleAssociation($tx,$sessions);
   timelineFinanceRequire($saleDate===$date,'finance_goods_sale_date');
  }else $session=$sessions[$code]??null;
  timelineFinanceRequire(($session && ($goodsSale || in_array($type,['payment','refund'],true) || substr($session['starts_at'],0,10)===$date)) ||
    ($code==='' && ($goodsSale || in_array($type,['payment','refund','discount'],true))),'finance_allocation_appointment');
  $postings[]=[$type,$code,$date,$amount,mb_substr(trim($tx['method']??''),0,100)];
  $totals[$type]+=$amount;
 }
 sort($postings,SORT_REGULAR);
 $fingerprint=timelineHash([$postings,$snapshot['difference_toman']??null]);
 $sourceCounts=[];
 foreach ($postings as [$type,$code,$date,$amount,$method]) {
  $key=timelineHash([$type,$date,$amount,$method]);
  $sourceCounts[$key]=($sourceCounts[$key]??0)+1;
 }
 foreach (q("SELECT tx_type,tx_date,amount_toman,method FROM import_financial_transactions
      WHERE record_id=? AND is_snapshot=0 AND amount_toman<>0",[$recordId])->fetchAll() as $old) {
  $key=timelineHash([$old['tx_type'],$old['tx_date'],(int)$old['amount_toman'],mb_substr(trim($old['method']),0,100)]);
  if(($sourceCounts[$key]??0)<=0)
   throw new TimelineReview('financial_archive_reconciliation_review','finance_archive_posting_mismatch');
  $sourceCounts[$key]--;
 }
 $applied=q('SELECT finance_hash FROM boghrat_timeline_patients WHERE record_id=?',[$recordId])->fetchColumn();
 $append=$applied!==false && !hash_equals($applied,$fingerprint);
 if($append)timelineFinanceRequire($allowAppend,'finance_replay_fingerprint');
 $opening=q("SELECT * FROM patient_account_ledger WHERE pid=? AND entry_type='opening_balance' AND voided=0 FOR UPDATE",[$pid])->fetchAll();
 $snapshotBalance=isset($snapshot['difference_toman'])?-(int)$snapshot['difference_toman']:null;
 timelineFinanceRequire(count($opening)<=1,'finance_opening_multiple');
 if ($opening) {
  $row=$opening[0];
  timelineFinanceRequire($row['source_system']==='boghrat' && $row['entry_key']==='boghrat-opening:'.$pid &&
      (int)$row['source_record_id']===$recordId,'finance_opening_ownership');
  $openingBalance=(int)$row['debit_toman']-(int)$row['credit_toman'];
 }
 if (!$postings) {
  timelineFinanceRequire(!$append,'finance_replay_removed_postings');
  if (($snapshotBalance??0)!==0 || ($openingBalance??0)!==0)
   timelineFinanceRequire(isset($openingBalance) && $openingBalance===$snapshotBalance,'finance_opening_balance');
  foreach (['payments_toman','refunds_toman','discounts_toman','service_revenue_toman','goods_revenue_toman'] as $field)
   timelineFinanceRequire(empty($snapshot[$field]),'finance_opening_snapshot_only');
  return $fingerprint;
 }
 $balance=$totals['service_charge']-$totals['discount']-$totals['payment']+$totals['refund'];
 foreach(['service_revenue_toman','goods_revenue_toman'] as $field)
  if(isset($snapshot[$field]))timelineFinanceRequire(is_int($snapshot[$field]) && $snapshot[$field]>=0 &&
       $snapshot[$field]<=$totals['service_charge'],'finance_snapshot_revenue');
 if (isset($snapshot['service_revenue_toman'],$snapshot['goods_revenue_toman']))
  timelineFinanceRequire((int)$snapshot['service_revenue_toman']+(int)$snapshot['goods_revenue_toman']===$totals['service_charge'],'finance_snapshot_revenue');
 $services=0;$goods=0;
 foreach($events as $event){
  $services+=(int)($event['verified_service_charge_toman']??0);
  $goods+=(int)($event['verified_goods_charge_toman']??0);
 }
 if($services+$goods===$totals['service_charge']){
  timelineFinanceRequire(!isset($snapshot['service_revenue_toman']) || $snapshot['service_revenue_toman']===$services,'finance_snapshot_revenue');
  timelineFinanceRequire(!isset($snapshot['goods_revenue_toman']) || $snapshot['goods_revenue_toman']===$goods,'finance_snapshot_revenue');
 }
 foreach (['payment'=>'payments_toman','refund'=>'refunds_toman','discount'=>'discounts_toman'] as $type=>$field)
  if (isset($snapshot[$field])) timelineFinanceRequire((int)$snapshot[$field]===$totals[$type],'finance_snapshot_total');
 timelineFinanceRequire($snapshotBalance===null || $snapshotBalance===$balance,'finance_snapshot_balance');
 if ($applied!==false && !$append) return $fingerprint;
 timelineFinanceRequire(!$opening,'finance_opening_ledger_conflict');
 $bills=[];$receipts=[];$dates=[];$standaloneDiscounts=[];$standaloneCharges=[];
 foreach ($postings as [$type,$code,$date,$amount,$method]) {
  $dates[$date]=true;
  if ($type==='discount' && $code==='') {
   // A dated general discount is a credit to the patient account, not
   // a payment or a fabricated visit. Preserve each occurrence.
   $standaloneDiscounts[]=[$date,$amount,$method];
  } elseif ($type==='service_charge' && $code==='') {
   $standaloneCharges[]=[$date,$amount,$method];
  } elseif ($type==='service_charge'||$type==='discount') {
   $bills[$code][$type]=($bills[$code][$type]??0)+$amount;
  } else $receipts[]=[$code,$date,$type==='refund'?-$amount:$amount,$method];
 }
 // Existing source bills must remain present with identical amounts.
 if($append){
  foreach(q('SELECT a.appointment_code,b.base_toman,b.discount_toman,b.net_toman FROM boghrat_appointment_identity a
       JOIN physio_sessions s ON s.id=a.session_id JOIN episode_billing b ON b.episode_id=s.episode_id
       WHERE a.record_id=? FOR UPDATE',[$recordId])->fetchAll() as $old){
   $bill=$bills[(string)$old['appointment_code']]??null;
   $base=$bill['service_charge']??0;$discount=$bill['discount']??0;
   timelineFinanceRequire($bill!==null && (int)$old['base_toman']===$base &&
      (int)$old['discount_toman']===$discount && (int)$old['net_toman']===$base-$discount,'finance_existing_charge');
  }
 }
 $expectedLedger=[];
 $discountCounts=[];
 foreach($standaloneDiscounts as [$date,$amount,$method]){
  $base=timelineHash([$date,$amount,$method]);
  $key='boghrat-discount:'.$recordId.':'.timelineHash([$base,$discountCounts[$base]=($discountCounts[$base]??0)+1]);$expectedLedger[$key]=true;
  $old=q('SELECT pid,source_record_id,source_system,entry_type,entry_date,debit_toman,credit_toman,voided FROM patient_account_ledger WHERE entry_key=? FOR UPDATE',[$key])->fetch();
  if($old){
   timelineFinanceRequire((int)$old['pid']===$pid && (int)$old['source_record_id']===$recordId &&
    $old['source_system']==='boghrat' && $old['entry_type']==='discount' && $old['entry_date']===$date &&
    (int)$old['debit_toman']===0 && (int)$old['credit_toman']===$amount && !(int)$old['voided'],'finance_existing_discount');
  }else{
   q("INSERT INTO patient_account_ledger(pid,entry_date,entry_type,debit_toman,credit_toman,reference,source_system,source_record_id,entry_key,created_by)
     VALUES(?,?,'discount',0,?,'تخفیف بقراط بدون نوبت','boghrat',?,?,?)",[$pid,$date,$amount,$recordId,$key,$actor]);
  }
 }
 $chargeCounts=[];
 foreach($standaloneCharges as [$date,$amount,$method]){
  $base=timelineHash([$date,$amount,$method]);
  $key='boghrat-goods-charge:'.$recordId.':'.timelineHash([$base,$chargeCounts[$base]=($chargeCounts[$base]??0)+1]);$expectedLedger[$key]=true;
  $old=q('SELECT pid,source_record_id,source_system,entry_type,entry_date,debit_toman,credit_toman,voided FROM patient_account_ledger WHERE entry_key=? FOR UPDATE',[$key])->fetch();
  if($old){
   timelineFinanceRequire((int)$old['pid']===$pid && (int)$old['source_record_id']===$recordId &&
    $old['source_system']==='boghrat' && $old['entry_type']==='charge' && $old['entry_date']===$date &&
    (int)$old['debit_toman']===$amount && (int)$old['credit_toman']===0 && !(int)$old['voided'],'finance_existing_goods_charge');
  }else q("INSERT INTO patient_account_ledger(pid,entry_date,entry_type,debit_toman,credit_toman,reference,source_system,source_record_id,entry_key,created_by)
     VALUES(?,?,'charge',?,0,'فروش کالا بقراط بدون نوبت','boghrat',?,?,?)",[$pid,$date,$amount,$recordId,$key,$actor]);
 }
 if($append)foreach(q("SELECT entry_key FROM patient_account_ledger WHERE source_record_id=? AND source_system='boghrat' FOR UPDATE",[$recordId])->fetchAll() as $old)
  timelineFinanceRequire(isset($expectedLedger[$old['entry_key']]),'finance_replay_removed_ledger_entry');
 foreach ($bills as $code=>$bill) {
  $session=$sessions[$code];
  $episode=(int)$session['episode_id'];
  $base=$bill['service_charge']??0;$discount=$bill['discount']??0;
  timelineFinanceRequire($base>=$discount,'finance_discount_exceeds_charge');
  timelineFinanceRequire((int)q('SELECT COUNT(*) FROM physio_sessions WHERE episode_id=?',[$episode])->fetchColumn()===1,'finance_episode_session_count');
  $old=q('SELECT base_toman,discount_toman,net_toman FROM episode_billing WHERE episode_id=? FOR UPDATE',[$episode])->fetch();
  $expected=[$base,$discount,$base-$discount];
  if ($old) timelineFinanceRequire(array_map('intval',array_values($old))===$expected,'finance_existing_charge');
  else {
   $fee=(int)q('SELECT fee_toman FROM physio_episodes WHERE id=? FOR UPDATE',[$episode])->fetchColumn();
   timelineFinanceRequire($fee===0||$fee===$base-$discount,'finance_charge_fee');
   q("INSERT INTO episode_billing(episode_id,mode,base_toman,discount_name,discount_kind,discount_value,discount_toman,net_toman)
      VALUES(?,'manual',?,?,'fixed',?,?,?)",[$episode,$base,$discount?'تخفیف بقراط':'',$discount,$discount,$base-$discount]);
   q('UPDATE physio_episodes SET fee_toman=? WHERE id=?',[$base-$discount,$episode]);
  }
 }
 $native=q("SELECT p.*,DATE(p.created_at) payment_date FROM physio_payments p JOIN physio_episodes e ON e.id=p.episode_id
     WHERE e.pid=? AND p.voided=0 AND DATE(p.created_at) BETWEEN ? AND ? FOR UPDATE",
     [$pid,min(array_keys($dates)),max(array_keys($dates))])->fetchAll();
 $priorPayments=[];
 if($append){
  foreach(q('SELECT n.transaction_key,p.*,DATE(p.created_at) payment_date,e.pid,
     (SELECT COUNT(*) FROM physio_sessions s WHERE s.episode_id=p.episode_id) session_count
     FROM boghrat_native_payments n JOIN physio_payments p ON p.id=n.payment_id
     JOIN physio_episodes e ON e.id=p.episode_id WHERE n.record_id=? FOR UPDATE',[$recordId])->fetchAll() as $old){
   $priorPayments[$old['transaction_key']]=$old;
   // A previous mapped receipt must not be used to satisfy a new occurrence.
   $native=array_filter($native,fn($p)=>(int)$p['id']!==(int)$old['id']);
  }
 }
 $counts=[];
 foreach ($receipts as [$code,$date,$amount,$method]) {
  $episode=(int)($sessions[$code]['episode_id']??0);
  $base=timelineHash([$code,$date,$amount,$method]);
  $key=timelineHash([$base,$counts[$base]=($counts[$base]??0)+1]);
  if(isset($priorPayments[$key])){
   $old=$priorPayments[$key];
   timelineFinanceRequire((int)$old['pid']===$pid && !(int)$old['voided'] &&
      (int)$old['amount_toman']===$amount && $old['reference']===$method && $old['payment_date']===$date &&
      ($episode?(int)$old['episode_id']===$episode:(int)$old['session_count']===0),'finance_existing_payment');
   unset($priorPayments[$key]);
   continue;
  }
  $matches=array_values(array_filter($native,fn($p)=>$p['payment_date']===$date && (int)$p['amount_toman']===$amount
    && $episode===(int)$p['episode_id'] && $method!=='' && $method===$p['reference']));
  if ($matches) {
   timelineFinanceRequire(count($matches)===1 && $episode===(int)$matches[0]['episode_id'] &&
      $method!=='' && $method===$matches[0]['reference'] && $counts[$base]===1,'finance_existing_payment');
   $payment=(int)$matches[0]['id'];
   unset($native[array_search($matches[0],$native,true)]);
  } else {
   if (!$episode) $episode=timelineEpisode($pid,$date,$actor);
   q('INSERT INTO physio_payments(episode_id,amount_toman,reference,created_by,created_at) VALUES(?,?,?,?,?)',
    [$episode,$amount,$method,$actor,$date]);
   $payment=timelineLastId();
  }
  q('INSERT INTO boghrat_native_payments(record_id,transaction_key,payment_id) VALUES(?,?,?)',[$recordId,$key,$payment]);
 }
 // Unmatched native entries inside the source window require review before replacing an opening.
 timelineFinanceRequire(!$priorPayments,'finance_replay_removed_payment');
 timelineFinanceRequire(!$native,'finance_existing_ledger');
 return $fingerprint;
}

function timelineForms(array $fields,int $recordId,int $pid): void {
 $groups=[];
 foreach ($fields as $field) $groups[$field['form_name']][]=$field;
 foreach ($groups as $name=>$items) {
  $template=importFormTemplateId((string)$name);
  $date='';
  foreach ($items as $item) {
   if (!empty($item['is_meta']) && $item['field_name']==='تاریخ ثبت فرم') $date=$item['field_value'];
  }
  $existing=q("SELECT id,pid,source_submitted_jalali FROM clinic_form_submissions
     WHERE template_id=? AND source_system='boghrat' AND source_record_id=? FOR UPDATE",[$template,$recordId])->fetch();
  if ($existing) {
   timelineRequire((int)$existing['pid']===$pid && (!$date || !$existing['source_submitted_jalali'] ||
     importSourceDate($existing['source_submitted_jalali'])===timelineDate($date)),'admission_form_review');
   $submission=(int)$existing['id'];
  } else {
   q("INSERT INTO clinic_form_submissions(template_id,pid,source_system,source_record_id,source_submitted_jalali,source_submitted_date)
      VALUES(?,?,'boghrat',?,?,?)",[$template,$pid,$recordId,$date,$date?timelineDate($date):null]);
   $submission=timelineLastId();
  }
  foreach ($items as $item) {
   if (!empty($item['is_meta'])) continue;
   $label=mb_substr(trim($item['field_name']),0,160);
   if ($label==='') continue;
   $key=importSourceKey($label);
   $type=in_array($item['field_type'],['text','date','number','textarea','select','checkbox'],true)?$item['field_type']:'text';
   q('INSERT INTO clinic_form_template_fields(template_id,field_key,label,field_type,sort_order,required,source_field_name)
      VALUES(?,?,?,?,?,0,?) ON DUPLICATE KEY UPDATE field_key=VALUES(field_key)',[$template,$key,$label,$type,(int)$item['sort_order'],$label]);
   $field=(int)q('SELECT id FROM clinic_form_template_fields WHERE template_id=? AND field_key=?',[$template,$key])->fetchColumn();
   $old=q('SELECT value_text FROM clinic_form_submission_values WHERE submission_id=? AND field_id=?',[$submission,$field])->fetchColumn();
   if ($old===false) q('INSERT INTO clinic_form_submission_values(submission_id,field_id,value_text) VALUES(?,?,?)',
      [$submission,$field,$item['field_value']]);
   elseif ($name==='فرم پذیرش' && $item['field_value']!=='' && $old!==$item['field_value']) {
    // Only enrich an existing imported field. Never overwrite an answer
    // missing from the verified merged source.
    $parts=explode(' | ',$item['field_value']);
    timelineRequire(trim($old)==='' || !array_diff(explode(' | ',$old),$parts),'admission_form_review');
    q('UPDATE clinic_form_submission_values SET value_text=? WHERE submission_id=? AND field_id=? AND value_text=?',
      [$item['field_value'],$submission,$field,$old]);
   }
   else timelineRequire($item['field_value']==='' || $old===$item['field_value'],'admission_form_review');
  }
 }
}

function timelineDocumentAssociation(array $file,array $sessions): array {
 $basis=(string)($file['assignment_basis']??'');
 $fallback=$basis==='latest_patient_appointment_policy';
 $dateText=(string)($file['date']??'');
 $date=$dateText!==''?MasihaJalali::fromPersianDate($dateText):null;
 if(!$date){
  timelineRequire($fallback,'source_date_unconfirmed');
  $date=null;
  $dateText='';
 }
 $code=(string)$file['code'];
 $session=null;
 if($fallback){
  timelineRequire($code==='' && (string)($file['appointment_date']??'')==='','attachment_ownership_unconfirmed');
  // The sessions map is constructed inside the current verified patient's
  // transaction. Choose the most recent starts_at; ID breaks equal-time ties.
  foreach($sessions as $candidateCode=>$candidate){
   if($session===null || [$candidate['starts_at'],(int)$candidate['id']]>[$session['starts_at'],(int)$session['id']]){
    $session=$candidate;
    $code=(string)$candidateCode;
   }
  }
  $basis=$session?'latest_patient_appointment_policy':'general_no_appointment_policy';
 }else{
  $session=$sessions[$code]??null;
  timelineRequire($code==='' || ($session && substr($session['starts_at'],0,10)===timelineDate($file['appointment_date'])),'attachment_ownership_unconfirmed');
  $basis=$code!==''?($basis?:'source_appointment'):'source_general';
 }
 return ['date'=>$date,'date_text'=>$dateText,'code'=>$code,'session_id'=>$session?(int)$session['id']:null,
         'basis'=>$basis,'source_code'=>$fallback?null:($code?:null)];
}

function timelineDocument(array $file,array $sessions,int $recordId,int $pid,array $paths,array &$created): int {
 $association=timelineDocumentAssociation($file,$sessions);
 $date=$association['date'];$code=$association['code'];$sessionId=$association['session_id'];
 $basis=$association['basis'];
 $name=mb_substr(basename(str_replace('\\','/',(string)$file['name'])),0,255);
 $temp=realpath($file['temp_path']);
 $tmpRoot=realpath($paths['tmp']);
 timelineRequire($temp && $tmpRoot && str_starts_with($temp,$tmpRoot.DIRECTORY_SEPARATOR) &&
    is_file($temp) && !is_link($file['temp_path']),'attachment_path_invalid');
 $bytes=filesize($temp);
 $sha=hash_file('sha256',$temp);
 timelineRequire($bytes>0 && $bytes<=10*1024*1024 && hash_equals($sha,(string)$file['sha256']),'attachment_bytes_invalid');
 $mime=(new finfo(FILEINFO_MIME_TYPE))->file($temp);
 $extensions=['image/jpeg'=>'jpg','image/png'=>'png','image/webp'=>'webp','image/gif'=>'gif','image/tiff'=>'tif',
  'image/bmp'=>'bmp','image/x-ms-bmp'=>'bmp','application/pdf'=>'pdf',
  'application/msword'=>'doc','application/vnd.openxmlformats-officedocument.wordprocessingml.document'=>'docx',
  'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'=>'xlsx',
  'application/vnd.openxmlformats-officedocument.presentationml.presentation'=>'pptx',
  'application/vnd.ms-excel'=>'xls','application/vnd.ms-powerpoint'=>'ppt'];
 timelineRequire(isset($extensions[$mime]),'attachment_format_unconfirmed');
 $key=timelineHash([$code,$date,$sha,$name]);
 $document=q('SELECT id,bytes,mime,storage_name,storage_area FROM physio_patient_documents WHERE pid=? AND content_sha256=? FOR UPDATE',
             [$pid,$sha])->fetch();
 if ($document) {
  $location=$document['storage_area']==='boghrat-import'?$paths['attached']:$GLOBALS['config']['storage'].'/documents';
  $original=$location.'/'.basename($document['storage_name']);
  timelineRequire((int)$document['bytes']===$bytes && is_file($original) &&
     hash_equals($sha,(string)hash_file('sha256',$original)),'attachment_existing_bytes_unconfirmed');
  $documentId=(int)$document['id'];
 } else {
  $storageName=substr(hash_hmac('sha256','timeline-document:'.$pid.':'.$sha,$GLOBALS['config']['secret']),0,48).'.'.$extensions[$mime];
  $target=$paths['attached'].'/'.$storageName;
  if (file_exists($target)) {
   timelineRequire(!is_link($target) && is_file($target) && hash_equals($sha,(string)hash_file('sha256',$target)),
     'attachment_existing_bytes_unconfirmed');
  } else {
   if (!rename($temp,$target)) throw new RuntimeException('attachment_write');
   $created[]=$target;
  }
  if (!chmod($target,0600)) throw new RuntimeException('attachment_permissions');
  q("INSERT INTO physio_patient_documents(pid,title,storage_name,mime,bytes,created_at,storage_area,source_system,
     source_record_id,source_date_jalali,source_appointment_code,content_sha256)
     VALUES(?,?,?,?,?,COALESCE(?,NOW()),'boghrat-import','boghrat',?,?,?,?)",[$pid,
     mb_substr($name?:importMediaTitle(['source_scope'=>$code?'appointment':'documents','appointment_code'=>$code,
       'source_date_jalali'=>$association['date_text']]),0,150),$storageName,$mime,$bytes,$date,$recordId,$association['date_text']?:null,$association['source_code'],$sha]);
  $documentId=timelineLastId();
 }
 q('INSERT INTO boghrat_document_occurrences(record_id,occurrence_key,document_id,session_id,source_date,original_name,assignment_basis)
    VALUES(?,?,?,?,?,?,?) ON DUPLICATE KEY UPDATE occurrence_key=VALUES(occurrence_key)',
    [$recordId,$key,$documentId,$sessionId,$date,$name,$basis]);
 if ($sessionId) q('INSERT INTO physio_session_documents(session_id,document_id) VALUES(?,?)
    ON DUPLICATE KEY UPDATE document_id=VALUES(document_id)',[$sessionId,$documentId]);
 return $document?0:(int)$bytes;
}

function timelineLinkArchivedDocuments(int $recordId,int $pid,array $sessions): void {
 foreach ($sessions as $code=>$session) {
  $rows=q("SELECT m.document_id,m.source_date_jalali,m.original_name,m.content_sha256
      FROM import_media m JOIN physio_patient_documents d ON d.id=m.document_id
      WHERE m.record_id=? AND m.source_scope='appointment' AND m.appointment_code=? AND d.pid=? AND m.status='attached'",
      [$recordId,$code,$pid])->fetchAll();
  foreach ($rows as $item) {
   $date=importSourceDate($item['source_date_jalali']);
   if (!$date || $date!==substr($session['starts_at'],0,10)) continue;
   $key=timelineHash([$code,$date,$item['content_sha256'],$item['original_name']]);
   q('INSERT INTO physio_session_documents(session_id,document_id) VALUES(?,?)
      ON DUPLICATE KEY UPDATE document_id=VALUES(document_id)',[$session['id'],$item['document_id']]);
   q('INSERT INTO boghrat_document_occurrences(record_id,occurrence_key,document_id,session_id,source_date,original_name)
      VALUES(?,?,?,?,?,?) ON DUPLICATE KEY UPDATE occurrence_key=VALUES(occurrence_key)',
      [$recordId,$key,$item['document_id'],$session['id'],$date,$item['original_name']]);
  }
 }
}

function timelineQueueFinance(array $run,array $identity,int $recordId,int $pid,string $diagnostic,int $checkpointId,bool $revisit,array $detail=[]): string {
 $account=$run['account_key'];
 $key=$identity['source_key'];
 q("INSERT INTO import_finance_reviews(case_ref,account_key,source_key,run_id,page_no,row_no,record_id,pid,
      diagnostic,first_seen_at,last_failed_at) VALUES(?,?,?,?,?,?,?,?,?,NOW(6),NOW(6))
    ON DUPLICATE KEY UPDATE run_id=VALUES(run_id),page_no=VALUES(page_no),row_no=VALUES(row_no),
      diagnostic=VALUES(diagnostic),status='pending',last_failed_at=NOW(6),resolved_at=NULL",
    [bin2hex(random_bytes(16)),$account,$key,$run['id'],$identity['page'],$identity['row'],$recordId,$pid,$diagnostic]);
 $ref=q('SELECT case_ref FROM import_finance_reviews WHERE account_key=? AND source_key=?',[$account,$key])->fetchColumn();
 q("UPDATE import_checkpoints SET page_no=?,row_no=?,status='incomplete',error_code='finance_review_pending',revisited=? WHERE id=?",
   [$identity['page'],$identity['row'],(int)$revisit,$checkpointId]);
 $reason=str_starts_with($diagnostic,'finance_snapshot')?'cumulative_snapshot_mismatch':
   (($detail['reason']??'')==='cumulative_snapshot_mismatch'?'cumulative_snapshot_mismatch':'financial_transaction_mismatch');
 $kind=$reason==='cumulative_snapshot_mismatch'?'snapshot':'payment';
 $details=json_encode([['stage'=>'financial_reconciliation','section'=>'finance','reason'=>$reason,
                        'card_type'=>$kind,'transaction_count'=>max(0,(int)($detail['transaction_count']??0))]],JSON_THROW_ON_ERROR);
 q("UPDATE import_checkpoints SET error_detail=? WHERE id=?",[$details,$checkpointId]);
 if(!$revisit)q('UPDATE import_runs SET page_no=?,row_no=? WHERE id=?',[$identity['page'],$identity['row']+1,$run['id']]);
 return $ref;
}

// Save only the portrait staged by the verified personal-tab extraction.
function timelineProfilePhoto(array $photo,int $pid,array &$created): string {
 global $config;
 if(q('SELECT 1 FROM patient_profile_photos WHERE pid=? FOR UPDATE',[$pid])->fetchColumn())return '';
 $status=$photo['status']??'absent';
 if($status==='absent')return '';
 if($status==='warning'){
  $code=$photo['code']??'';
  return in_array($code,['profile_photo_ambiguous','profile_photo_not_ready','profile_photo_format','profile_photo_size','profile_photo_download'],true)?$code:'profile_photo_download';
 }
 if($status!=='ready')return 'profile_photo_invalid';
 $root=realpath($config['storage'].'/importer/media/tmp');
 $temp=realpath((string)($photo['temp_path']??''));
 if(!$root||!$temp||!str_starts_with($temp,$root.DIRECTORY_SEPARATOR)||!is_file($temp))return 'profile_photo_invalid';
 $size=filesize($temp);
 if(!$size||$size>10*1024*1024)return 'profile_photo_size';
 $sha=(string)($photo['sha256']??'');
 if(!preg_match('/^[a-f0-9]{64}$/D',$sha)||!hash_equals($sha,(string)hash_file('sha256',$temp)))return 'profile_photo_invalid';
 $mime=(new finfo(FILEINFO_MIME_TYPE))->file($temp);
 $extensions=['image/jpeg'=>'jpg','image/png'=>'png','image/webp'=>'webp'];
 if(!isset($extensions[$mime]))return 'profile_photo_format';
 $dim=@getimagesize($temp);
 if(!$dim||$dim[0]<1||$dim[1]<1||$dim[0]>5000||$dim[1]>5000||$dim[0]*$dim[1]>16000000)return 'profile_photo_dimensions';
 if(disk_free_space($config['storage'])-$size<536870912)return 'profile_photo_storage';
 $dir=$config['storage'].'/patient-photos';
 if(!is_dir($dir)&&!@mkdir($dir,0700,true)&&!is_dir($dir))return 'profile_photo_storage';
 $name=bin2hex(random_bytes(24)).'.'.$extensions[$mime];
 $dest=$dir.'/'.$name;
 if(!@copy($temp,$dest)){@unlink($dest);return 'profile_photo_storage';}
 if(!@chmod($dest,0600)){@unlink($dest);return 'profile_photo_storage';}
 $created[]=$dest;
 // The patient and identity are already bound inside timelineSave's transaction.
 q('INSERT INTO patient_profile_photos(pid,storage_name,mime) VALUES(?,?,?)',[$pid,$name,$mime]);
 return 'profile_photo_saved';
}

function timelineSave(array $input,int $runId): array {
 global $db,$config;
 $created=[];
 $db->beginTransaction();
 try {
  q('SELECT id FROM import_connections WHERE id=1 FOR UPDATE');
  $run=q('SELECT * FROM import_runs WHERE id=? FOR UPDATE',[$runId])->fetch();
  if (!$run || $run['status']!=='running') {
   $db->rollBack();
   return ['ok'=>false,'stop'=>true];
  }
  $identity=$input['identity'];
  $entry=q('SELECT id,status,counted,error_code FROM import_checkpoints WHERE run_id=? AND source_key=? FOR UPDATE',
            [$runId,$identity['source_key']])->fetch();
  timelineRequire($entry && $entry['status']===(empty($input['revisit'])?'pending':'incomplete'),'checkpoint_missing');
  if (!(int)$entry['counted'] && (int)$run['total_limit']>0 && (int)$run['processed']>=(int)$run['total_limit']) {
   $db->rollBack();
   return ['ok'=>false,'error'=>'total_limit'];
  }
  $proof=$input['identity_observation']??[];
  $observed=q('SELECT * FROM import_identity_observations
    WHERE account_key=? AND page_no=? AND row_no=? FOR UPDATE',
    [$run['account_key'],$identity['page'],$identity['row']])->fetch();
  $verified=['name'=>$identity['name'],'mobile'=>$identity['mobile'],'national'=>$identity['national_id']];
 $secondary=$identity['profile']['mobile_secondary']??'';
 timelineRequire(is_string($secondary) && ($secondary==='' || (MasihaOtp::mobile($secondary)===$secondary && $secondary!==$verified['mobile'])),'patient_identity_conflict');
 if($secondary!=='')$verified['mobile_secondary']=$secondary;
  $idMode=sourceIdMode($runId);
  timelineRequire($idMode===isset($input['source_id_proof']),'source_id_unconfirmed');
  if($idMode){
   $sourceProof=$input['source_id_proof'];
   $target=sourceIdGate($run,$identity,$sourceProof,$verified);
   $route=sourceIdRoute($run,$verified,$target['source_id'],$input['appointments']);
   // Keep legacy record keys intact for financial and historical references.
   // The new checkpoint is already locked by its independent source ID key.
   $identity['source_key']=$route['key'];
  }else{
  timelineRequire($observed && $observed['mobile_observed'] && $observed['mobile_key'] && $observed['technical_code']===null &&
    $observed['mobile_key']===mobileIdentityKey('mobile',$identity['mobile']) &&
    $observed['profile_hash']===mobileIdentityProfileHash($verified) &&
    ($identity['profile']['mobile']??null)===$verified['mobile'] &&
    ($identity['profile']['national_id']??null)===$verified['national'] &&
    $observed['row_hash']===($proof['row_hash']??null) &&
    $observed['source_key']===($proof['source_key']??null) &&
    $observed['canonical_key']===$identity['source_key'],'patient_identity_conflict');
  timelineRequire(!q('SELECT 1 FROM import_identity_observations WHERE account_key=?
    AND (parser_verified=1 OR mobile_key IS NOT NULL)
    AND (page_no<>? OR row_no<>?) AND (source_key=? OR canonical_key=? OR contact_key=? OR mobile_key=?
      OR national_key=? OR source_key=? OR canonical_key=?) LIMIT 1',
    [$run['account_key'],$identity['page'],$identity['row'],$observed['source_key'],
     $observed['canonical_key'],$observed['contact_key'],$observed['mobile_key'],$observed['national_key'],
     $observed['national_key'],$observed['national_key']])->fetchColumn(),'patient_identity_conflict');
  $keys=array_filter([$observed['source_key'],$observed['canonical_key'],$observed['contact_key'],
                      $observed['mobile_key'],$observed['national_key']]);
  foreach($keys as $key)
   timelineRequire(!importIdentityQuarantined($run['account_key'],$key),'patient_identity_conflict');
  $route=mobileIdentityRoute($run,$verified,[$observed['source_key'],$observed['contact_key'],$observed['national_key']],
                             (int)$identity['page'],(int)$identity['row']);
  timelineRequire($route['key']===$identity['source_key'],'patient_identity_conflict');
  }
  if($idMode)timelineRequire(importPatientAutoEnabled(),'auto_register_required');
  [$recordId,$pid,$newRecord]=timelinePatient($identity,$run,$route);
  if($idMode)sourceIdBind($run,$target['source_id'],$recordId,$pid);
  $photoCode=timelineProfilePhoto(is_array($input['profile_photo']??null)?$input['profile_photo']:[],$pid,$created);
  if($photoCode!=='')q('INSERT INTO import_events(run_id,code,page_no,row_no) VALUES(?,?,?,?)',[$runId,$photoCode,$identity['page'],$identity['row']]);
  $case=q('SELECT case_ref,record_id,pid,status,diagnostic FROM import_finance_reviews
     WHERE account_key=? AND source_key=? FOR UPDATE',[$run['account_key'],$identity['source_key']])->fetch();
  if($case){
   timelineRequire((int)$case['record_id']===$recordId && (int)$case['pid']===$pid,'patient_identity_conflict');
   if($case['status']==='pending'){
    if($idMode){
     // Preserve existing financial case and clinical records, persist only
     // the independently verified ID mapping and the new review checkpoint.
     q("UPDATE import_checkpoints SET status='incomplete',error_code='finance_review_pending' WHERE id=?",[$entry['id']]);
     if(!(int)$entry['counted']){
      q('UPDATE import_checkpoints SET counted=1 WHERE id=?',[$entry['id']]);
      q('UPDATE import_runs SET processed=processed+1,saved=saved+?,duplicates=duplicates+? WHERE id=?',
        [$newRecord?1:0,$newRecord?0:1,$runId]);
     }
     $db->commit();
     return ['ok'=>true,'finance_pending'=>true,'case_ref'=>$case['case_ref'],'diagnostic'=>$case['diagnostic'],
             'record_id'=>$recordId,'pid'=>$pid,'new_record'=>$newRecord];
    }
    $db->rollBack();
    return ['ok'=>false,'error'=>'finance_review_pending'];
   }
  }
  $sessions=[];
  $connection=importConfig();
  $withItems=[];$known=[];$new=[];
  foreach ($input['appointments'] as $event) {
   foreach (['service_items','goods_items'] as $field) {
    $items=$event[$field]??[];
    if (!$items) continue;
    $keys=array_map('timelineHash',$items);
    sort($keys,SORT_STRING);
    $withItems[]=[$event['code'],$field,$keys];
   }
   $review=timelineHistoryReview($run['account_key'],$pid,(string)$event['code']);
   if (!empty($review['session_id']))
    $known[]=$event;
   else $new[]=$event;
  }
  $goodsSales=$input['goods_sales']??[];
  foreach($goodsSales as $sale)$withItems[]=['standalone_goods',timelineHash($sale)];
  sort($withItems,SORT_REGULAR);
  $itemsHash=timelineHash($withItems);
  $oldHash=q('SELECT items_hash FROM boghrat_timeline_patients WHERE record_id=?',[$recordId])->fetchColumn();
  $duplicateGoods=[];
  if($oldHash!==false && !hash_equals($oldHash,$itemsHash)){
   timelineRequire($idMode,'appointment_items_reconciliation_review');
   $duplicateGoods=timelineAssertReplayItems($input['appointments'],$goodsSales,$recordId,$pid);
  }
  $allocated=[];
  foreach($input['transactions'] as $tx)
   if(empty($tx['is_snapshot']) && (string)$tx['appointment_code']!=='')
    $allocated[$tx['appointment_code']]=true;
  $historyMismatch=($input['history_finance_mismatch']??false)===true;
  $dependent=[];
  foreach ([...$known,...$new] as $event) {
   $code=$event['code'];
   timelineAppointmentRequire(!isset($sessions[$code]) && !isset($dependent[$code]),'duplicate_code_in_save',$event);
   if($historyMismatch || isset($allocated[$code]) || !empty($event['service_items']) || !empty($event['goods_items']))
    $dependent[$code]=$event;
   else $sessions[$code]=timelineSession($event,$recordId,$pid,$run,$connection['clinic_name']);
  }
  $independent=$sessions;
  $diagnostic=null;
  q('SAVEPOINT timeline_finance');
  try {
   timelineFinanceRequire(!$historyMismatch,'finance_history_reconciliation');
   foreach($dependent as $code=>$event){
    $sessions[$code]=timelineSession($event,$recordId,$pid,$run,$connection['clinic_name']);
    timelineItems($event,$sessions[$code],$recordId,$pid);
   }
   timelineStandaloneGoods($goodsSales,$sessions,$recordId,$pid);
   $finance=timelineFinance($input['transactions'],$input['snapshot'],$sessions,$pid,$recordId,(int)$run['created_by'],[...$input['appointments'],...$goodsSales],$idMode);
   timelineApplyDuplicateGoodsPlan($duplicateGoods,$recordId,$pid,(int)$run['created_by']);
  } catch(TimelineReview $exception){
   if($exception->diagnostic===null)throw $exception;
   $diagnostic=$exception->diagnostic;
   q('ROLLBACK TO SAVEPOINT timeline_finance');
   $sessions=$independent;
  }
  q('RELEASE SAVEPOINT timeline_finance');
  timelineForms($input['forms'],$recordId,$pid);
  $paths=importMediaPaths();
  $used=(int)q("SELECT (SELECT COALESCE(SUM(bytes),0) FROM import_records)+
   (SELECT COALESCE(SUM(bytes),0) FROM import_versions)+(SELECT COALESCE(SUM(bytes),0) FROM import_media)+
   (SELECT COALESCE(SUM(bytes),0) FROM physio_patient_documents WHERE source_system='boghrat' AND
     EXISTS (SELECT 1 FROM boghrat_document_occurrences o WHERE o.document_id=physio_patient_documents.id)
     AND NOT EXISTS (SELECT 1 FROM import_media m WHERE m.document_id=physio_patient_documents.id))")->fetchColumn();
  foreach ($input['files'] as $file) {
   if($diagnostic!==null && (isset($dependent[$file['code']]) || (($file['assignment_basis']??'')==='latest_patient_appointment_policy' && $dependent)))continue;
   $used+=timelineDocument($file,$sessions,$recordId,$pid,$paths,$created);
   timelineRequire((!(int)$run['storage_mb'] || $used<=(int)$run['storage_mb']*1048576) &&
                    disk_free_space($config['storage'])>=536870912,'media_storage_limit');
  }
  timelineLinkArchivedDocuments($recordId,$pid,$sessions);
  if($diagnostic!==null){
   $ref=timelineQueueFinance($run,$identity,$recordId,$pid,$diagnostic,(int)$entry['id'],!empty($input['revisit']),is_array($input['history_finance_detail']??null)?$input['history_finance_detail']:[]);
  }else{
   q('INSERT INTO boghrat_timeline_patients(record_id,pid,items_hash,finance_hash) VALUES(?,?,?,?)
     ON DUPLICATE KEY UPDATE items_hash=VALUES(items_hash),finance_hash=VALUES(finance_hash)',[$recordId,$pid,$itemsHash,$finance]);
   if($case && $case['status']==='retry_requested')
    q("UPDATE import_finance_reviews SET status='resolved',resolved_at=NOW(6),run_id=?,page_no=?,row_no=?
      WHERE case_ref=?",[$runId,$identity['page'],$identity['row'],$case['case_ref']]);
   q("UPDATE import_checkpoints c JOIN import_runs prior ON prior.id=c.run_id
      SET c.status='complete',c.error_code='' WHERE prior.account_key=? AND c.source_key=? AND c.run_id<>?
       AND c.status='incomplete' AND c.error_code IN ('finance_review_pending',".IMPORT_LEGACY_FINANCE_ERRORS.")",
     [$run['account_key'],$identity['source_key'],$runId]);
  }
  // In source-ID mode the checkpoint and counters are finalized only after
  // the independent Gallery and Documents scans have both been verified.
  // This leaves an idempotent incomplete checkpoint if the browser/media
  // phase is interrupted and lets the next run resume only missing media.
  if (!(int)$entry['counted'] && (!$idMode || $diagnostic!==null)) {
   q('UPDATE import_checkpoints SET counted=1 WHERE id=?',[$entry['id']]);
   q('UPDATE import_runs SET processed=processed+1,saved=saved+?,duplicates=duplicates+? WHERE id=?',
      [$newRecord?1:0,$newRecord?0:1,$runId]);
  }
  $db->commit();
  if($diagnostic!==null)return ['ok'=>true,'finance_pending'=>true,'case_ref'=>$ref,'diagnostic'=>$diagnostic,
                                'record_id'=>$recordId,'pid'=>$pid,'new_record'=>$newRecord];
  return ['ok'=>true,'record_id'=>$recordId,'pid'=>$pid,'new_record'=>$newRecord];
 } catch (Throwable $exception) {
  if ($db->inTransaction()) $db->rollBack();
  foreach ($created as $path) unlink($path);
  if ($exception instanceof TimelineReview) {
   $result=['ok'=>false,'error'=>$exception->getMessage()];
   if($exception->diagnostic!==null)$result['diagnostic']=$exception->diagnostic;
   if($exception->detail!==null)$result['detail']=$exception->detail;
   return $result;
  }
  if ($exception instanceof PDOException && in_array((int)($exception->errorInfo[1]??0),[1205,1213],true))
   return ['ok'=>false,'error'=>'timeline_write_retry'];
  throw $exception;
 }
}
