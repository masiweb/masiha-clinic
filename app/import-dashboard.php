<?php
// Read-only dashboard for the ID-based importer. No engine state is modified here.
function importDashboardMetric(string $label,$value,string $kind=''):void{
 echo '<div class="import-metric '.e($kind).'"><span>'.e($label).'</span><strong>'.e(fa($value)).'</strong></div>';
}
function importDashboardFragments(array $c):array{
 $account=importAccount($c);
 $r=q('SELECT * FROM import_runs WHERE account_key=? ORDER BY id DESC LIMIT 1',[$account])->fetch();
 $record=q("SELECT COUNT(*) n,COALESCE(SUM(r.bytes),0) bytes,COALESCE(SUM(r.pid IS NOT NULL),0) linked,
 COALESCE(SUM(EXISTS(SELECT 1 FROM boghrat_timeline_patients t WHERE t.record_id=r.id AND t.pid=r.pid)),0) verified
 FROM import_records r WHERE r.account_key=?",[$account])->fetch();
 $docs=q("SELECT COUNT(*) n,COALESCE(SUM(d.bytes),0) bytes,COALESCE(SUM(d.mime LIKE 'image/%'),0) images
 FROM physio_patient_documents d WHERE d.source_system='boghrat' AND
 (EXISTS(SELECT 1 FROM import_records r WHERE r.id=d.source_record_id AND r.account_key=?)
 OR EXISTS(SELECT 1 FROM boghrat_document_occurrences o JOIN import_records r ON r.id=o.record_id WHERE o.document_id=d.id AND r.account_key=?))",[$account,$account])->fetch();
 $legacy=q("SELECT COALESCE(SUM(m.status='stored'),0) staged,COALESCE(SUM(m.status='error'),0) errors
 FROM import_media m JOIN import_records r ON r.id=m.record_id WHERE r.account_key=?",[$account])->fetch();
 $photos=(int)q("SELECT COUNT(*) FROM patient_profile_photos p WHERE EXISTS(SELECT 1 FROM import_records r WHERE r.pid=p.pid AND r.account_key=?)",[$account])->fetchColumn();
 $finance=q("SELECT COALESCE(SUM(status='pending'),0) pending,COALESCE(SUM(status='retry_requested'),0) retrying,COALESCE(SUM(status='resolved'),0) resolved
 FROM import_finance_reviews WHERE account_key=?",[$account])->fetch();
 $financeLegacy=(int)q("SELECT COUNT(*) FROM import_checkpoints k JOIN import_runs rr ON rr.id=k.run_id WHERE rr.account_key=? AND k.status='incomplete' AND k.error_code IN (".IMPORT_LEGACY_FINANCE_ERRORS.")",[$account])->fetchColumn();
 $check=['complete'=>0,'incomplete'=>0,'pending'=>0];$held=[];$photoErrors=0;
 if($r){
  foreach(q("SELECT status,COUNT(*) n FROM import_checkpoints WHERE run_id=? GROUP BY status",[$r['id']])->fetchAll() as $row)$check[$row['status']]=(int)$row['n'];
  $held=q("SELECT k.page_no,k.row_no,k.error_code,k.error_detail,t.verified_name,t.ordinal,l.page_no current_page,l.row_no current_row
    FROM import_checkpoints k LEFT JOIN boghrat_source_id_targets t ON t.run_id=k.run_id AND t.source_key=k.source_key
    LEFT JOIN boghrat_source_id_live_targets l ON l.run_id=t.run_id AND l.ordinal=t.ordinal
    WHERE k.run_id=? AND k.status='incomplete' ORDER BY k.page_no,k.row_no LIMIT 100",[$r['id']])->fetchAll();
  $photoErrors=(int)q("SELECT COUNT(*) FROM import_events WHERE run_id=? AND code LIKE 'profile_photo_%' AND code<>'profile_photo_saved'",[$r['id']])->fetchColumn();
 }
 $parts=[];
 ob_start();
 echo '<section class="panel form-panel import-overview"><div class="import-heading"><div><h2>وضعیت انتقال</h2><p>موتور مبتنی بر شناسه یکتای بقراط</p></div><span class="import-state '.($r&&$r['status']==='running'?'active':'').'">'.e($r?importStatus($r['status']):'آماده شروع').'</span></div>';
 echo '<div class="import-metrics">';
 importDashboardMetric('پرونده کامل (کل)',(int)$record['verified'],'good');
 importDashboardMetric('ذخیره جدید (این اجرا)',(int)($r['saved']??0));
 importDashboardMetric('قبلاً موجود (این اجرا)',(int)($r['duplicates']??0));
 importDashboardMetric('ناقص (این اجرا)',$check['incomplete'],$check['incomplete']?'warn':'');
 importDashboardMetric('آرشیو بدون پرونده',(int)$record['n']-(int)$record['linked']);
 echo '</div>';
 if($r){
  $limit=(int)$r['total_limit'];$processed=(int)$r['processed'];
  $pct=$limit>0?min(100,round(100*$processed/$limit,1)):0;
  echo '<div class="import-progress-label"><span>پیشرفت اجرا '.fa($r['id']).' · '.fa($processed).' از '.($limit?fa($limit):'بدون سقف').'</span><span>'.($limit?fa($pct).'%':'نامحدود').'</span></div>';
  if($limit>0)echo '<progress max="100" value="'.e($pct).'"></progress>';
  echo '<p>نقطه ادامه: صفحه '.fa($r['page_no']).' · ردیف '.fa(importGlobalRowNumber((int)$r['page_no'],(int)$r['row_no'])).'</p><p class="import-message">'.e($r['message']).'</p>';
 }
 echo '</section>';$parts['overview']=ob_get_clean();
 ob_start();
 echo '<div class="import-controls">';
 if($r&&$r['status']==='running'){formstart('import_pause');hidden('run_id',$r['id']);echo '<button class="button secondary" type="submit">توقف انتقال</button></form>';}
 else{
  if($r&&($r['status']!=='complete'||$check['incomplete']>0)){formstart('import_resume');hidden('run_id',$r['id']);echo '<button class="button primary" type="submit">ادامه انتقال</button></form>';}
  formstart('import_start');hidden('start_page',1);hidden('start_row',1);echo '<button class="button '.($r?'secondary':'primary').'" type="submit">'.($r?'انتقال از ابتدا':'شروع انتقال').'</button></form>';
 }
 if(!$r||$r['status']!=='running')echo '<a class="button secondary import-reset-button" href="/imports?reset=1">حذف داده‌های واکشی‌شده</a>';
 echo '<a class="button secondary" href="/imports?browser=1" target="_blank" rel="noopener noreferrer">مرورگر بقراط</a></div>';
 $parts['controls']=ob_get_clean();
 ob_start();
 if($held){
  echo '<section class="panel form-panel">';
  echo '<details class="import-review"><summary>پرونده‌های ناقص این اجرا ('.fa($check['incomplete']).')</summary><div class="table-scroll"><table><thead><tr><th>نام مراجعه‌کننده</th><th>صفحه اخیر</th><th>ردیف در صفحه</th><th>محل خطا</th><th>دلیل و جزئیات</th></tr></thead><tbody>';
  foreach($held as $h){$code=$h['error_code'];$label=match($code){'timeline_attachment_ownership_unconfirmed'=>'انتساب مدرک به نوبت قابل تأیید نیست','timeline_attachment_date_unconfirmed'=>'تاریخ مدرک قابل تأیید نیست','timeline_position_unconfirmed'=>'موقعیت مدرک قابل تأیید نیست','browser_record_recovery_exhausted'=>'بازیابی ارتباط مرورگر برای این پرونده ناموفق بود','attachment_source_edits_unconfirmed'=>'تغییرات احتمالی فرم منبع؛ نیازمند بررسی','source_edit_state_unconfirmed'=>'وضعیت فرم منبع قابل تأیید نیست','recovery_popup_requires_review'=>'پنجره پرونده نیازمند بررسی دستی','recovery_popup_ambiguous'=>'پنجره‌های پرونده مبهم هستند','timeline_form_popup_ambiguous'=>'فرم باز منبع مبهم است','timeline_form_close_unconfirmed'=>'بستن فرم منبع تأیید نشد','readiness_timeout_personal_tab'=>'آماده نشدن اطلاعات شخصی','readiness_timeout_record_recovery'=>'بازیابی فهرست پس از پرونده ناموفق','readiness_timeout_attachment_download_exhausted'=>'دریافت پیوست پس از تلاش مجدد ناموفق','appointment_identity_conflict'=>'تعارض شناسه نوبت','appointment_status_unconfirmed'=>'وضعیت نوبت در بقراط قابل تأیید نیست','appointment_practitioner_unconfirmed'=>'درمانگر نوبت قابل تأیید نیست','appointment_evidence_conflict'=>'تعارض اطلاعات نوبت','finance_review_pending'=>'نیازمند بررسی مالی',default=>$code};echo '<tr><td>'.e($h['verified_name']?:'هنوز ثبت نشده').'</td><td>'.fa($h['current_page']??$h['page_no']).'</td><td>'.fa(1+(int)($h['current_row']??$h['row_no'])).'</td><td>'.fa($h['page_no']).' / '.fa(1+(int)$h['row_no']).'</td><td>'.e($label).' <small>'.e($code).'</small>';
   $details=json_decode($h['error_detail']??'[]',true);
   foreach(is_array($details)?$details:[] as $d){
    $reason=match($d['reason']??''){'missing_appointment_code'=>'کد نوبت یافت نشد','multiple_codes_in_block'=>'چند کد در یک بلوک نوبت','missing_appointment_date'=>'تاریخ نوبت یافت نشد','duplicate_code_same_date'=>'کد نوبت تکراری در یک تاریخ','duplicate_code_different_date'=>'کد نوبت تکراری در تاریخ‌های متفاوت','history_timeline_date_mismatch'=>'تاریخ در سابقه و پرونده متفاوت است','appointment_field_mismatch'=>'مقدار یکی از مشخصات نوبت متفاوت است','code_owned_by_other_patient'=>'کد به پرونده دیگری متصل است','mapped_date_mismatch'=>'تاریخ با نوبت مقصد متفاوت است',default=>$d['reason']??'مرحله خطا'};
    echo '<div>'.e($reason);foreach(['appointment_code'=>'کد','date'=>'تاریخ','previous_date'=>'تاریخ قبلی','section'=>'بخش','card'=>'کارت','block'=>'بلوک','code_count'=>'تعداد کد','field'=>'فیلد','stage'=>'مرحله','attempt'=>'تلاش'] as $f=>$label2)if(isset($d[$f]))echo ' · '.e($label2).': '.e((string)$d[$f]);echo '</div>';
   }
   if(!$details)echo '<div>جزئیات دقیق هنوز ثبت نشده؛ نیازمند بررسی مجدد</div>';echo '</td></tr>';}
  echo '</tbody></table></div></details></section>';
 }
 $parts['held']=ob_get_clean();
 ob_start();
 echo '<section class="panel form-panel"><div class="import-heading"><div><h2>تصاویر و پیوست‌ها</h2><p>آمار ذخیره‌شده در حساب فعلی بقراط</p></div></div><div class="import-metrics">';
 importDashboardMetric('عکس پروفایل پرونده‌های انتقالی',$photos,'good');
 importDashboardMetric('تصاویر پرونده',(int)$docs['images'],'good');
 importDashboardMetric('سایر پیوست‌ها',(int)$docs['n']-(int)$docs['images']);
 importDashboardMetric('کل مدارک متصل',(int)$docs['n']);
 importDashboardMetric('آرشیو منتظر اتصال',(int)$legacy['staged']);
 importDashboardMetric('خطای آرشیو قدیمی',(int)$legacy['errors']);
 importDashboardMetric('هشدار عکس پروفایل (این اجرا)',$photoErrors,$photoErrors?'warn':'');
 importDashboardMetric('حجم مدارک (MB)',number_format((int)$docs['bytes']/1048576,2));
 echo '</div></section>';$parts['media']=ob_get_clean();
 ob_start();
 echo '<section class="panel form-panel"><h2>بررسی مالی انتقال</h2><p>مغایرت‌های ثبت‌شده برای حساب فعلی؛ صفر بودن صف به معنی تأیید همه پرونده‌های بررسی‌نشده نیست.</p><div class="import-metrics">';
 importDashboardMetric('در انتظار اصلاح',(int)$finance['pending'],(int)$finance['pending']?'warn':'');
 importDashboardMetric('در صف بررسی مجدد',(int)$finance['retrying']);
 importDashboardMetric('مغایرت رفع‌شده',(int)$finance['resolved'],'good');
 importDashboardMetric('موارد قدیمی',$financeLegacy);
 echo '</div></section>';$parts['finance_stats']=ob_get_clean();
 ob_start();importFinanceReviewPanel($account);$parts['finance_cases']=str_replace('<h2>بررسی مالی انتقال</h2>','<h2>جزئیات مغایرت‌ها</h2>',ob_get_clean());
 return $parts;
}
function importDashboardLive():never{
 if(!user()||user()['role']!=='admin'){http_response_code(403);exit;}
 header('Content-Type: application/json; charset=utf-8');header('Cache-Control: no-store, private');
 if($_SERVER['REQUEST_METHOD']!=='GET'){http_response_code(405);exit;}
 $c=importConfig();
 if(session_status()===PHP_SESSION_ACTIVE)session_write_close();
 try{echo json_encode(['ok'=>true,'parts'=>importDashboardFragments($c)],JSON_UNESCAPED_UNICODE|JSON_THROW_ON_ERROR);}
 catch(Throwable $ex){http_response_code(500);echo '{"ok":false}';}
 exit;
}
function importDashboardPanel(array $c):void{
 echo '<link rel="stylesheet" href="/assets/import-dashboard.css?v=3"><div class="import-dashboard" id="import-dashboard">';
 $parts=importDashboardFragments($c);echo '<div data-import-fragment="controls" class="import-top-controls">'.$parts['controls'].'</div>';unset($parts['controls']);
 echo '<div class="import-livebar"><span class="import-live-dot"></span><span id="import-live-status" role="status">به‌روزرسانی خودکار هر ۳ ثانیه</span></div>';
 foreach($parts as $key=>$html)echo '<div data-import-fragment="'.e($key).'">'.$html.'</div>';
 echo '</div><script defer src="/assets/import-dashboard.js?v=3"></script>';
}
