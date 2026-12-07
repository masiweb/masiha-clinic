<?php

const IMPORT_LEGACY_FINANCE_ERRORS = "'financial_reconciliation_review','financial_archive_reconciliation_review'";

function importFinancePending(string $account): bool {
 return (bool)q("SELECT 1 FROM import_finance_reviews WHERE account_key=? AND status<>'resolved' LIMIT 1",[$account])->fetchColumn()
  || (bool)q("SELECT 1 FROM import_checkpoints c JOIN import_runs r ON r.id=c.run_id
   WHERE r.account_key=? AND c.status='incomplete' AND c.error_code IN (".IMPORT_LEGACY_FINANCE_ERRORS.") LIMIT 1",
   [$account])->fetchColumn();
}

function importFinanceRetry(): void {
 importNeed();
 global $db;
 $id=num('finance_review_id',1);
 $db->beginTransaction();
 q('SELECT id FROM import_connections WHERE id=1 FOR UPDATE');
 if(q("SELECT 1 FROM import_runs WHERE status='running' LIMIT 1")->fetchColumn())
  throw new DomainException('برای درخواست بررسی دوباره، ابتدا انتقال را متوقف کنید.');
 $result=q("UPDATE import_finance_reviews SET status='retry_requested',retry_requested_at=NOW(6),retry_requested_by=?
  WHERE id=? AND account_key=? AND status='pending' AND last_failed_at=?",
  [user()['id'],$id,importAccount(importConfig()),val('last_failed_at',26,true)]);
 if(!$result->rowCount())throw new DomainException('وضعیت بررسی تغییر کرده است. صفحه را دوباره بارگذاری کنید.');
 $db->commit();
 flash('درخواست ثبت شد. انتقال را دستی ادامه دهید تا شواهد فعلی منبع دوباره بررسی شوند.');
 go('/imports');
}

function importFinanceReviewPanel(string $account): void {
 importNeed();
 $page=max(1,min(1000000,(int)($_GET['finance_page']??1)));
 $cases=q("SELECT case_ref,id,page_no,row_no,record_id,pid,diagnostic,status,
    first_seen_at,last_failed_at,retry_requested_at,resolved_at
   FROM import_finance_reviews WHERE account_key=? ORDER BY (status='resolved'),id LIMIT 25 OFFSET ".(($page-1)*25),
   [$account])->fetchAll();
 echo '<section class="panel form-panel" id="finance-review"><h2>بررسی مالی انتقال</h2>';
 echo '<p>اصلاح را در منبع مجاز انجام دهید، سپس درخواست بررسی دوباره را ثبت و انتقال را دستی ادامه دهید.</p>';
 foreach($cases as $case){
  $status=match($case['status']){
   'pending'=>'در انتظار اصلاح',
   'retry_requested'=>'در صف بررسی دوباره',
   'resolved'=>'تطبیق تأیید شد',
  };
  echo '<details><summary>'.e($case['case_ref']).' · '.e($status).' · صفحه '.fa($case['page_no']).
   '، ردیف '.fa(importGlobalRowNumber((int)$case['page_no'],(int)$case['row_no'])).'</summary>';
  echo '<p>دلیل: <code>'.e($case['diagnostic']).'</code></p>';
  echo '<p><a href="?record='.(int)$case['record_id'].'">رکورد انتقال '.fa($case['record_id']).'</a>'.
   ' · پرونده مسیحا '.fa($case['pid']).'</p>';
  foreach(['first_seen_at'=>'ایجاد','last_failed_at'=>'آخرین مغایرت','retry_requested_at'=>'درخواست بررسی','resolved_at'=>'تأیید'] as $field=>$label)
   if($case[$field])echo '<p>'.e($label).' · '.e($case[$field]).'</p>';
  if($case['status']==='pending'){
   formstart('import_finance_retry');
   hidden('finance_review_id',$case['id']);
   hidden('last_failed_at',$case['last_failed_at']);
   formend('درخواست بررسی پس از اصلاح','/imports');
  }
  echo '</details>';
 }
 $legacy=q("SELECT c.run_id,c.page_no,c.row_no,c.error_code,ir.id record_id,ir.pid
   FROM import_checkpoints c JOIN import_runs r ON r.id=c.run_id
   LEFT JOIN import_records ir ON ir.account_key=r.account_key AND ir.source_key=c.source_key
   WHERE r.account_key=? AND c.status='incomplete' AND c.error_code IN (".IMPORT_LEGACY_FINANCE_ERRORS.")
   ORDER BY c.id LIMIT 25 OFFSET ".(($page-1)*25),[$account])->fetchAll();
 foreach($legacy as $entry){
  echo '<details><summary>نقطه بررسی مالی قبلی · صفحه '.fa($entry['page_no']).'، ردیف '.
   fa(importGlobalRowNumber((int)$entry['page_no'],(int)$entry['row_no'])).'</summary><p><code>'.
   e($entry['error_code']).'</code> · در انتظار تأیید هویت و بررسی دوباره</p>';
  if($entry['pid'])echo '<p><a href="?record='.(int)$entry['record_id'].'">رکورد انتقال '.fa($entry['record_id']).
   '</a> · پرونده مسیحا '.fa($entry['pid']).'</p>';
  formstart('import_resume');
  hidden('run_id',$entry['run_id']);
  formend('ادامه دستی برای بررسی نقطه قبلی','/imports');
  echo '</details>';
 }
 if(!$cases&&!$legacy)echo '<p>موردی برای بررسی ثبت نشده است.</p>';
 if($page>1)echo '<a href="?finance_page='.($page-1).'#finance-review">صفحه قبل</a> ';
 if(count($cases)===25||count($legacy)===25)echo '<a href="?finance_page='.($page+1).'#finance-review">صفحه بعد</a>';
 echo '</section>';
}
