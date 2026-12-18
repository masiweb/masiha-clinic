import unittest
from parser import split_services, extract_history_summary
from timeline_v2 import validate_history_finance, merge_appointments

class ServiceQuantityTests(unittest.TestCase):
    def test_quantity_and_revenue_reconciliation(self):
        for separator in ('، ', ', ', '\n'):
            with self.subTest(separator=separator):
                history=(
                    '[[masiha:appointment]]\n1405/09/22\nکد نوبت: 101\n'
                    'خدمات ارائه شده: پکیج نمونه (4,800,000)'+separator+
                    '۲ ⨯ DN(alon) (1,000,000)\n'
                    'هزینه خدمات: 7,380,000\nکالاهای ثبت شده: 1 ⨯ کالای نمونه\n'
                    '[[masiha:card_end]]\n[[masiha:payment]]\n1405/09/22\n'
                    '7,380,000\nتومان کارتخوان\n[[masiha:card_end]]\n'
                    'درآمد خدمات: 6,800,000\nدرآمد کالاها: 580,000\n'
                    'پرداختی ها: 7,380,000\nمابه التفاوت: 0\n')
                result=extract_history_summary(history, verified_only=True)
                validate_history_finance(result)
                event,=merge_appointments(result['events'], [])
                self.assertEqual(event['service_items'],[
                    {'name':'پکیج نمونه','amount_toman':4800000},
                    {'name':'DN(alon)','amount_toman':1000000},
                    {'name':'DN(alon)','amount_toman':1000000}])
                self.assertEqual(event['verified_service_charge_toman'],6800000)
                self.assertEqual(event['verified_goods_charge_toman'],580000)
                self.assertEqual(sum(t['amount_toman'] for t in result['transactions'] if t['type']=='service_charge'),7380000)
                self.assertEqual(sum(t['amount_toman'] for t in result['transactions'] if t['type']=='payment'),7380000)

    def test_no_quantity_or_price_is_invented(self):
        self.assertEqual(split_services('DN(alon) (1,000,000)'),[{'name':'DN(alon)','amount_toman':1000000}])
        self.assertEqual(split_services('3 × آزمایش'),[{'name':'آزمایش','amount_toman':None}]*3)
        self.assertEqual(split_services('تمرین (الف، ب) (100)، ۲ x DN(alon) (50)'),[
            {'name':'تمرین (الف، ب)','amount_toman':100},{'name':'DN(alon)','amount_toman':50},{'name':'DN(alon)','amount_toman':50}])

if __name__=='__main__': unittest.main()
