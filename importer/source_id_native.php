<?php
/** Source IDs are account-scoped, opaque, and never inferred from contacts. */
function sourceIdValid($id): bool {
 return is_string($id) && preg_match('/^[A-Za-z0-9_-]{1,128}$/D',$id)===1;
}
function sourceIdKey(string $account,string $id): string {
 if(!sourceIdValid($id)) throw new RuntimeException('invalid_source_id');
 return hash('sha256','boghrat:patient:v1:'.$account.':'.$id);
}
function sourceIdMode(int $runId): bool {
 return (bool)q("SELECT 1 FROM information_schema.TABLES WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='boghrat_source_id_runs'")->fetchColumn() &&
  (bool)q('SELECT 1 FROM boghrat_source_id_runs WHERE run_id=?',[$runId])->fetchColumn();
}
function sourceIdMediaScansComplete(int $recordId): bool {
 if($recordId<1)return false;
 $gallery=q("SELECT (status='complete' AND saved_count=expected_count)
             FROM import_media_scans WHERE record_id=? AND source_scope='gallery'
             ORDER BY updated_at DESC,scope_key DESC LIMIT 1",[$recordId])->fetchColumn();
 $documents=q("SELECT (status='complete' AND saved_count=expected_count)
               FROM import_media_scans WHERE record_id=? AND source_scope='documents'
               ORDER BY updated_at DESC,scope_key DESC LIMIT 1",[$recordId])->fetchColumn();
 return (bool)$gallery && (bool)$documents;
}
function sourceIdLiveMode(int $runId):bool{
 return (bool)q("SELECT 1 FROM information_schema.TABLES WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='boghrat_source_id_live_runs'")->fetchColumn() &&
  (bool)q('SELECT 1 FROM boghrat_source_id_live_runs WHERE run_id=?',[$runId])->fetchColumn();
}
function sourceIdGate(array $run,array $identity,array $proof,array $verified): array {
 $id=$proof['source_id']??null;
 timelineRequire(sourceIdValid($id),'source_id_unconfirmed');
 $ordinal=((int)$identity['page']-1)*10+(int)$identity['row']+1;
 if(sourceIdLiveMode((int)$run['id'])){
  $target=q('SELECT t.* FROM boghrat_source_id_targets t JOIN boghrat_source_id_live_targets l ON l.run_id=t.run_id AND l.ordinal=t.ordinal
   WHERE t.run_id=? AND t.source_id=? AND l.page_no=? AND l.row_no=? FOR UPDATE',[$run['id'],$id,$identity['page'],$identity['row']])->fetch();
 }else{
  $target=q('SELECT * FROM boghrat_source_id_targets WHERE run_id=? AND ordinal=? FOR UPDATE',[$run['id'],$ordinal])->fetch();
 }
 timelineRequire($target && $target['source_id']===$id &&
  $target['source_key']===$identity['source_key'] &&
  $target['source_key']===sourceIdKey($run['account_key'],$id) &&
  $target['row_hash']===($proof['row_hash']??null) &&
  $target['profile_hash']===mobileIdentityProfileHash($verified) &&
  ($identity['profile']['mobile']??null)===$verified['mobile'] &&
  ($identity['profile']['national_id']??null)===$verified['national'],
  'source_id_unconfirmed');
 return $target;
}
function sourceIdRoute(array $run,array $verified,string $sourceId,array $appointments): array {
 $account=$run['account_key'];$key=sourceIdKey($account,$sourceId);
 $mapped=q('SELECT * FROM boghrat_patient_source_ids WHERE account_key=? AND boghrat_patient_id=? FOR UPDATE',[$account,$sourceId])->fetch();
 $owners=[];
 foreach($appointments as $event){
  $code=(string)($event['code']??'');
  timelineRequire(preg_match('/^\d{1,40}$/D',$code)===1,'appointment_identity_conflict');
  $date=timelineDate($event['date']);
  // Appointment codes corroborate independently identified ownership.
  // A code from another already-bound patient cannot route this chart.
  $hits=q("SELECT a.record_id,a.source_date,r.pid,r.national_id,r.mobile,r.display_name
      FROM boghrat_appointment_identity a JOIN import_records r ON r.id=a.record_id
      WHERE a.account_key=? AND a.appointment_code=?
      UNION ALL
      SELECT r.id,e.event_date,r.pid,r.national_id,r.mobile,r.display_name
      FROM import_patient_events e JOIN import_records r ON r.id=e.record_id
      WHERE r.account_key=? AND e.appointment_code=?",
      [$account,$code,$account,$code])->fetchAll();
  foreach($hits as $hit){
   if($mapped){
    if((int)$hit['record_id']!==(int)$mapped['record_id'])continue;
   }else{
    $other=q('SELECT 1 FROM boghrat_patient_source_ids WHERE account_key=? AND record_id=? FOR UPDATE',
             [$account,$hit['record_id']])->fetchColumn();
    if($other)continue;
    $patient=$hit['pid']?q('SELECT * FROM patients WHERE pid=? FOR UPDATE',[$hit['pid']])->fetch():null;
    $national=$verified['national'];
    $sameNational=$national!=='' && ($hit['national_id']===$national || ($patient['national_id']??null)===$national);
    // A name/phone pair can be shared. Reusing an unbound legacy chart
    // requires an independently verified national ID in addition to the visit.
    if(!$sameNational)continue;
   }
   timelineAppointmentRequire($hit['source_date']===$date,'mapped_date_mismatch',$event);
   $owners[(int)$hit['record_id']]=true;
  }
 }
 if($mapped)$owners[(int)$mapped['record_id']]=true;
 timelineRequire(count($owners)<=1,'source_id_ownership_conflict');
 $record=null;$patient=null;
 if($owners){
  $rid=(int)array_key_first($owners);
  $record=q('SELECT * FROM import_records WHERE id=? AND account_key=? FOR UPDATE',[$rid,$account])->fetch();
  timelineRequire($record && !empty($record['pid']),'source_id_legacy_review');
  $other=q('SELECT boghrat_patient_id FROM boghrat_patient_source_ids WHERE account_key=? AND record_id=? FOR UPDATE',[$account,$rid])->fetchColumn();
  timelineRequire($other===false || $other===$sourceId,'source_id_ownership_conflict');
  $patient=q('SELECT * FROM patients WHERE pid=? FOR UPDATE',[$record['pid']])->fetch();
  timelineRequire($patient && (!$mapped || (int)$mapped['pid']===(int)$patient['pid']) &&
   importPatientNameMatches($verified['name'],$patient),'source_id_legacy_review');
  timelineRequire(!q('SELECT 1 FROM import_records WHERE account_key=? AND pid=? AND id<>? LIMIT 1',[$account,$patient['pid'],$rid])->fetchColumn(),'source_id_ownership_conflict');
  timelineRequire($verified['national']==='' || empty($patient['national_id']) || $patient['national_id']===$verified['national'],'source_id_national_conflict');
  timelineRequire($verified['national']==='' || empty($record['national_id']) || $record['national_id']===$verified['national'],'source_id_national_conflict');
  if(!$mapped){
   timelineRequire(!importIdentityQuarantined($account,$record['source_key']),'source_id_legacy_review');
   // A previous chart may have been mistakenly merged. Require all known
   // source appointment codes to be present in this verified timeline.
   $codes=array_map(fn($e)=>(string)$e['code'],$appointments);
   $oldCodes=q("SELECT appointment_code FROM boghrat_appointment_identity WHERE record_id=? UNION SELECT appointment_code FROM import_patient_events WHERE record_id=? AND appointment_code<>''",
     [$rid,$rid])->fetchAll(PDO::FETCH_COLUMN);
   foreach($oldCodes as $oldCode)timelineRequire(in_array((string)$oldCode,$codes,true),'source_id_legacy_review');
  }
  if($verified['national']!=='')
   timelineRequire(!q('SELECT 1 FROM patients WHERE national_id=? AND pid<>? LIMIT 1 FOR UPDATE',[$verified['national'],$patient['pid']])->fetchColumn(),'source_id_national_conflict');
  // A legacy mapping is established only through actual appointment evidence,
  // never through name/phone/row position. Existing bound IDs are authoritative.
 } else {
  // Unbound prior charts with matching contact or national ID need independent
  // evidence. A previously bound chart with a DIFFERENT source ID does not
  // block creation just because the name or phone is identical.
  $mobile=$verified['mobile'];$national=$verified['national'];
  $suffix=substr($mobile,1);
  $records=q("SELECT r.*,m.boghrat_patient_id FROM import_records r
   LEFT JOIN boghrat_patient_source_ids m ON m.account_key=r.account_key AND m.record_id=r.id
   WHERE r.account_key=? AND m.record_id IS NULL AND (".mobileIdentitySuffix('r.mobile')."=? OR r.national_id=? OR
     ((r.mobile='' OR r.mobile IS NULL) AND r.display_name=?)) FOR UPDATE",
     [$account,$suffix,$national!==''?$national:null,$verified['name']])->fetchAll();
  foreach($records as $r){
   $samePhone=mobileIdentityStoredMobile($r['mobile']??'')===$mobile;
   $sameName=importNormalizePersonName($r['display_name'])===importNormalizePersonName($verified['name']);
   timelineRequire(!($samePhone&&$sameName) && !($national!==''&&$r['national_id']===$national) &&
    !($sameName&&empty($r['mobile'])),'source_id_legacy_review');
  }
  $charts=q("SELECT p.*,m.boghrat_patient_id FROM patients p
   LEFT JOIN boghrat_patient_source_ids m ON m.account_key=? AND m.pid=p.pid
   WHERE ".mobileIdentitySuffix('p.phone_cell')."=? OR p.national_id=? FOR UPDATE",
    [$account,$suffix,$national!==''?$national:null])->fetchAll();
  foreach($charts as $p){
   timelineRequire($national==='' || $p['national_id']!==$national,'source_id_national_conflict');
   if($p['boghrat_patient_id']!==null)continue;
   timelineRequire(!(mobileIdentityStoredMobile($p['phone_cell']??'')===$mobile &&
     importPatientNameMatches($verified['name'],$p)),'source_id_legacy_review');
  }
  timelineRequire(!q('SELECT 1 FROM import_records WHERE account_key=? AND source_key=?',[$account,$key])->fetchColumn(),'source_id_ownership_conflict');
 }
 return ['key'=>$record['source_key']??$key,'record'=>$record,'patient'=>$patient];
}
function sourceIdBind(array $run,string $sourceId,int $recordId,int $pid):void{
 $account=$run['account_key'];
 $existing=q('SELECT record_id,pid FROM boghrat_patient_source_ids WHERE account_key=? AND boghrat_patient_id=? FOR UPDATE',[$account,$sourceId])->fetch();
 if($existing){
  timelineRequire((int)$existing['record_id']===$recordId && (int)$existing['pid']===$pid,'source_id_ownership_conflict');
  q('UPDATE boghrat_patient_source_ids SET last_seen_at=NOW() WHERE account_key=? AND boghrat_patient_id=?',[$account,$sourceId]);
 }else{
  timelineRequire(!q('SELECT 1 FROM boghrat_patient_source_ids WHERE account_key=? AND (record_id=? OR pid=?) LIMIT 1 FOR UPDATE',[$account,$recordId,$pid])->fetchColumn(),'source_id_ownership_conflict');
  q('INSERT INTO boghrat_patient_source_ids(account_key,boghrat_patient_id,record_id,pid) VALUES(?,?,?,?)',[$account,$sourceId,$recordId,$pid]);
 }
}
