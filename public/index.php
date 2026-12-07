<?php
require __DIR__.'/../app/bootstrap.php';require __DIR__.'/../app/booking-patient.php';require __DIR__.'/../app/ui.php';require __DIR__.'/../app/actions.php';require __DIR__.'/../app/views.php';require __DIR__.'/../app/admin-actions.php';require __DIR__.'/../app/admin-views.php';require __DIR__.'/../app/admin-api.php';require __DIR__.'/../app/import.php';
require __DIR__.'/../app/patient-finance.php';require __DIR__.'/../app/patient-report.php';require __DIR__.'/../app/patient-invoice.php';require __DIR__.'/../app/bulk-appointments.php';require __DIR__.'/../app/reception-agenda.php';require __DIR__.'/../app/appointment-views.php';require __DIR__.'/../app/reception-live.php';
$path=parse_url($_SERVER['REQUEST_URI'],PHP_URL_PATH);$error='';if($path==='/api/ai/form-fill')aiHandleApi();adminApi($path);
if($path==='/patient-photo')servePatientPhoto();
if($path==='/logo'){$f=$config['storage'].'/logo.png';if(is_file($f)){header('Content-Type: image/png');readfile($f);}else{header('Content-Type: image/svg+xml');echo '<svg xmlns="http://www.w3.org/2000/svg" width="1" height="1"/>';}exit;}
if(str_starts_with($path,'/patient/')&&$path!=='/patient/finance'){require __DIR__.'/../app/portal.php';exit;}
if($path==='/health'){header('Content-Type: application/json');echo json_encode(['ok'=>(int)q('SELECT 1')->fetchColumn()===1,'app'=>'masiha-clinic','version'=>'1.2.0','release'=>is_file(__DIR__.'/../deploy/release.json')?(json_decode(file_get_contents(__DIR__.'/../deploy/release.json'),true)['commit']??null):null]);exit;}
if($path==='/document'){
 $doc=q('SELECT * FROM physio_patient_documents WHERE id=?',[(int)($_GET['id']??0)])->fetch();if(!$doc){http_response_code(404);exit;}
 if(!(user()&&patientAllowed($doc['pid']))&&(!isset($_SESSION['pid'])||(int)$_SESSION['pid']!==(int)$doc['pid']||!q("SELECT pid FROM patients WHERE pid=? AND active=1 AND allow_patient_portal='YES'",[$_SESSION['pid']])->fetchColumn())){http_response_code(403);exit;}
 $area=(string)($doc['storage_area']??'documents');$dir=$area==='boghrat-import'?$config['storage'].'/importer/media/attached':$config['storage'].'/documents';$f=$dir.'/'.basename($doc['storage_name']);if(!is_file($f)){http_response_code(404);exit;}
 header('Content-Type: '.$doc['mime']);header('Content-Disposition: attachment; filename="document-'.(int)$doc['id'].'.'.(['application/pdf'=>'pdf','image/png'=>'png','image/jpeg'=>'jpg','image/webp'=>'webp','image/gif'=>'gif','image/tiff'=>'tif','image/bmp'=>'bmp','image/x-ms-bmp'=>'bmp'][$doc['mime']]??'bin').'"');header('Content-Length: '.filesize($f));readfile($f);exit;
}
function renderPage(string $path):void {
 if($path!=='/login'&&!user())go('/login');if(user())guardPage($path);
 match($path){'/','/index.php'=> (function(){need('dashboard');dashboardV2();})(),'/login'=>loginView(),'/patients'=>patientsView(),'/patients/new','/patients/edit'=>patientForm(),'/patient'=>patientView(),'/patient/finance'=>patientFinancialView(),'/episodes'=>episodesView(),'/episodes/new'=>episodeForm(),'/episode'=>episodeView(),'/sms/audience'=>audienceView(),'/sms/appointment-notices'=>bulkAppointmentNoticeView(),'/reports/patients'=>patientReportView(),'/reports/clinical'=>clinicalReportView(),'/progress'=>progressView(),'/document-classify'=>classifyDocumentView(),'/document-types'=>documentTypesView(),'/billing'=>billingView(),'/visit-history'=>historyReviewView(),'/display'=>displaySettingsView(),'/appointments'=>appointmentDashboard(),'/appointment/catalogs'=>appointmentCatalogView(),'/appointment/details'=>appointmentDetailsView(),'/availability'=>availabilityView(),'/turn-board'=>turnBoardView(),'/appointment/new'=>bookingView(),'/visit'=>visitTimelineView(),'/session'=>sessionView(),'/finance'=>financeV2(),'/reports/timing'=>visitTimingView(),'/reports'=>financeV2(true),'/settings'=>settingsView(),'/staff'=>adminStaff(),'/resources'=>resourcesView(),'/services'=>servicesView(),'/inventory'=>inventoryView(),'/sms'=>smsView(),'/labels'=>labelsView(),'/forms'=>formsView(),'/appearance'=>appearanceView(),'/ai/settings'=>aiSettingsView(),'/imports'=>importsView(),default=>(function(){http_response_code(404);echo 'این صفحه پیدا نشد. <a href="/">بازگشت به سامانه</a>';})()};
}
try {if($_SERVER['REQUEST_METHOD']==='POST')handlePost();}
catch(Throwable $ex){
 if($db->inTransaction())$db->rollBack();
 $error=$ex instanceof DomainException?$ex->getMessage():($ex instanceof PDOException&&$ex->getCode()==='23000'?'شماره همراه، کد ملی یا نام انتخاب‌شده قبلاً ثبت شده است.':'ذخیره اطلاعات انجام نشد. دوباره تلاش کنید.');
 if(!($ex instanceof DomainException))error_log('Masiha '.get_class($ex).' code '.$ex->getCode().' at '.basename($ex->getFile()).':'.$ex->getLine());
}
try {renderPage($path);}catch(Throwable $ex){http_response_code(500);error_log('Masiha render '.get_class($ex).' at '.basename($ex->getFile()).':'.$ex->getLine());echo 'نمایش صفحه با خطا مواجه شد. لطفاً دوباره تلاش کنید.';}
