"""Autonomous tests that run even if Django cannot be installed locally."""
import unittest
from assessment.student_logic import own_analysis_row, normalized_progress


class PortalLogicTests(unittest.TestCase):
    def test_exact_identity_match(self):
        rows={'students':[{'student_id':13,'name':'Учень А'}, {'student_id':14,'name':'Учень Б'}]}
        self.assertEqual(own_analysis_row(rows,14)['name'],'Учень Б')
        self.assertIsNone(own_analysis_row(rows,15))

    def test_no_name_fallback_for_legacy_results(self):
        self.assertIsNone(own_analysis_row({'students':[{'name':'Учень А'}]},13))

    def test_malformed_entries_do_not_leak(self):
        self.assertIsNone(own_analysis_row({'students':[None, {'student_id':True}, {'student_id':'13junk'}]},13))
        self.assertIsNone(own_analysis_row({'students':'anything'},13))
        self.assertIsNone(own_analysis_row({},13))

    def test_cost_is_inverted(self):
        self.assertEqual(normalized_progress(30,0,60,'cost'),50)
        self.assertEqual(normalized_progress(10,0,60,'cost'),83.33)
        self.assertEqual(normalized_progress(60,0,60,'cost'),0)

    def test_benefit(self):
        self.assertEqual(normalized_progress(75,0,100,'benefit'),75)
        self.assertEqual(normalized_progress(-50,0,100,'benefit'),0)

    def test_bad_scales_rejected(self):
        with self.assertRaises(ValueError): normalized_progress(10,100,0,'benefit')
        with self.assertRaises(ValueError): normalized_progress(10,0,100,'typo')


if __name__ == '__main__':
    unittest.main()
