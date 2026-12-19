import unittest
from unittest.mock import patch
from playwright.sync_api import sync_playwright
import worker as w

class Admission(unittest.TestCase):
 def test_answers(self):
  def fields(items,date=''):
   return w._structured_form_fields({'rows':[dict(label=k,answer=v) for k,v in items]},'فرم پذیرش',date)
  a=fields([('سوال؟','خیر'),('وضعیت تاهل:', '-'),('عدد','۰')],'1405/08/01')
  b=fields([('سوال ؟','بله'),('وضعیت تاهل','مجرد'),('عدد','-'),('جدید','پاسخ')],'1405/09/24')
  for left,right in ((a,b),(b,a)):
   merged=w._merge_timeline_form_fields(left,right)
   self.assertEqual(len(merged),5)
   self.assertEqual(merged,w._merge_timeline_form_fields(merged,right))
   values=[x['field_value'] for x in merged]
   for value in ('مجرد','0','پاسخ','1405/09/24'):self.assertIn(value,values)
   self.assertTrue(any(set(v.split(' | '))=={'خیر','بله'} for v in values))
 def test_tabs(self):
  with sync_playwright() as pw:
   browser=pw.chromium.launch(headless=True)
   page=browser.new_page()
   for answers in (['مجرد','-'],['-','مجرد'],['مجرد','مجرد'],['-','-','مجرد']):
    buttons=''.join(f'<div class="tabBtnCont"><button onclick="show(this,{i})">assignment فرم پذیرش</button></div>' for i in range(len(answers)))
    page.set_content("""<div id="panel">"""+buttons+"""<div class="mt-panel-body">سوابق</div></div>
    <script>window.reads=[];function show(el,i){
     window.reads.push(i);document.querySelectorAll('.selected').forEach(e=>e.classList.remove('selected'));
     el.parentElement.classList.add('selected');
     document.querySelector('.mt-panel-body').innerHTML='<form-fill style="display:block"><h3>فرم پذیرش</h3><div class="frmOnlyAnsweredCheckbox"><md-checkbox style="display:block" aria-checked="false">All</md-checkbox></div><div class="formGen-items-cont"><div><b class="darkMustard">وضعیت تاهل:</b><md-chip>'+window.answers[i]+'</md-chip></div></div></form-fill>';
    }</script>""")
    page.evaluate('a=>window.answers=a',answers)
    structured={};stages=[]
    with patch.object(w,'require_running'):
     result=w._read_record_sections(page.locator('#panel'),categories={'forms'},structured_forms=structured,download=lambda r,s,p:stages.append(s) or [])
    self.assertFalse(result[-1])
    self.assertEqual(page.evaluate('window.reads'),list(range(len(answers))))
    self.assertEqual(len(set(stages)),len(answers))
    self.assertEqual([x['field_value'] for x in structured['فرم پذیرش']],['مجرد'])
   browser.close()
