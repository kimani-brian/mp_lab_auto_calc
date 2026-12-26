from datetime import date

from dateutil.relativedelta import relativedelta

from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestLabAutoCalc(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Uom = cls.env['acs.lab.test.uom']
        cls.male = cls._patient('AC Male', 'male', 50)
        cls.female = cls._patient('AC Female', 'female', 50)

    @classmethod
    def _patient(cls, name, gender, age_years, extra_days=0):
        birthday = date.today() - relativedelta(years=age_years, days=extra_days)
        return cls.env['hms.patient'].create({'name': name, 'gender': gender, 'birthday': birthday})

    def _uom(self, name):
        if not name:
            return self.Uom
        return self.Uom.search([('name', '=ilike', name)], limit=1) or self.Uom.create({'name': name, 'code': name})

    def _test(self, name, params):
        """params: list of (name, uom)"""
        service = self.env['product.product'].create({'name': 'AC Service ' + name, 'type': 'service'})
        return self.env['acs.lab.test'].create({
            'name': name, 'product_id': service.id,
            'critearea_ids': [(0, 0, {
                'name': pname, 'sequence': 100, 'lab_uom_id': self._uom(uom).id or False,
                'result_value_type': 'quantitative',
                'range_line_ids': [(0, 0, {'normal_range': '1 - 2'})],
            }) for pname, uom in params],
        })

    def _configured(self, name, params):
        test = self._test(name, params)
        self.env['lab.test.critearea']._mp_apply_standard_formulas(test)
        return test

    def _result_vals(self, test, values, patient=None):
        return {
            'patient_id': (patient or self.male).id, 'test_id': test.id,
            'critearea_ids': [(0, 0, {
                'name': c.name, 'sequence': c.sequence, 'lab_uom_id': c.lab_uom_id.id,
                'normal_range': '1 - 2', 'result_value_type': 'quantitative',
                'acs_code': c.acs_code, 'acs_is_python_compute': c.acs_is_python_compute,
                'acs_python_code': c.acs_python_code,
                'result': values.get(c.name, ''),
            }) for c in test.critearea_ids],
        }

    def _result(self, test, values, patient=None):
        return self.env['patient.laboratory.test'].create(self._result_vals(test, values, patient))

    def _calc(self, test, values, patient=None):
        """Create a result, run the engine, return {parameter name: result}."""
        result = self._result(test, values, patient)
        result._mp_compute_lines()
        return {l.name: l.result for l in result.critearea_ids}

    def _instant(self, test, values, patient=None):
        """What the form does while typing: a new, unsaved record and the parent onchange."""
        vals = self._result_vals(test, values, patient)
        record = self.env['patient.laboratory.test'].new(vals)
        record._onchange_critearea_ids_auto_calc()
        return {l.name: l.result for l in record.critearea_ids}

    LIPID = [('TOTAL CHOLESTEROL', 'mmol/L'), ('TRIGLYCERIDES', 'mmol/L'), ('HDL CHOLESTEROL', 'mmol/L'),
             ('LDL CHOLESTEROL(calculated)', 'mmol/L'), ('NON-HDL CHOLESTEROL(calculated)', 'mmol/L'),
             ('TC/HDL RATIO', 'Ratio'), ('VLDL CHOLESTEROL(calculated)', 'mmol/L'),
             ('LDL/HDL RATIO', 'Ratio'), ('TRIGS/HDL RATIO', 'Ratio')]
    LIPID_IN = {'TOTAL CHOLESTEROL': '5.2', 'TRIGLYCERIDES': '1.7', 'HDL CHOLESTEROL': '1.3'}

    # ---- configuration ---------------------------------------------------------

    def test_inputs_get_codes_and_outputs_get_formulas(self):
        test = self._configured('AC Lipid', self.LIPID)
        by_name = {c.name: c for c in test.critearea_ids}
        self.assertEqual(by_name['TOTAL CHOLESTEROL'].acs_code, 'CHOL')
        self.assertEqual(by_name['TRIGLYCERIDES'].acs_code, 'TG')
        self.assertEqual(by_name['HDL CHOLESTEROL'].acs_code, 'HDL')
        for out in ('LDL CHOLESTEROL(calculated)', 'NON-HDL CHOLESTEROL(calculated)', 'TC/HDL RATIO',
                    'VLDL CHOLESTEROL(calculated)', 'LDL/HDL RATIO', 'TRIGS/HDL RATIO'):
            self.assertTrue(by_name[out].acs_is_python_compute, out)
            self.assertIn('mp_lab_auto_calc', by_name[out].acs_python_code, out)
        self.assertFalse(by_name['TOTAL CHOLESTEROL'].acs_is_python_compute)

    def test_measured_parameter_without_inputs_is_left_alone(self):
        test = self._configured('AC Measured LDL', [('LDL cholesterol', 'mmol/L')])
        self.assertFalse(test.critearea_ids.acs_is_python_compute)
        self.assertFalse(test.critearea_ids.acs_code)

    def test_apply_is_repeatable(self):
        test = self._configured('AC Repeat', self.LIPID)
        before = {c.id: (c.acs_code, c.acs_python_code, c.acs_is_python_compute) for c in test.critearea_ids}
        self.env['lab.test.critearea']._mp_apply_standard_formulas(test)
        after = {c.id: (c.acs_code, c.acs_python_code, c.acs_is_python_compute) for c in test.critearea_ids}
        self.assertEqual(before, after)
        self.assertEqual(len(test.critearea_ids), len(self.LIPID))

    def test_hand_written_formula_is_kept(self):
        test = self._test('AC Custom', self.LIPID)
        ldl = test.critearea_ids.filtered(lambda c: c.name.startswith('LDL CHOLESTEROL'))
        ldl.write({'acs_is_python_compute': True, 'acs_python_code': "result = 'custom'"})
        self.env['lab.test.critearea']._mp_apply_standard_formulas(test)
        self.assertEqual(ldl.acs_python_code, "result = 'custom'")

    def test_unedited_stub_is_replaced_and_stub_flag_on_inputs_is_cleared(self):
        test = self._test('AC Stub', self.LIPID)
        stub = "# Available variables:\n# lines: dict\n"
        chol = test.critearea_ids.filtered(lambda c: c.name == 'TOTAL CHOLESTEROL')
        ldl = test.critearea_ids.filtered(lambda c: c.name.startswith('LDL CHOLESTEROL'))
        (chol | ldl).write({'acs_is_python_compute': True, 'acs_python_code': stub})
        self.env['lab.test.critearea']._mp_apply_standard_formulas(test)
        self.assertFalse(chol.acs_is_python_compute)
        self.assertTrue(ldl.acs_is_python_compute)
        self.assertIn('Friedewald', ldl.acs_python_code)

    def test_other_codes_on_inputs_are_respected(self):
        test = self._test('AC Own Codes', self.LIPID)
        test.critearea_ids.filtered(lambda c: c.name == 'TRIGLYCERIDES').write({'acs_code': 'TRIG'})
        self.env['lab.test.critearea']._mp_apply_standard_formulas(test)
        ldl = test.critearea_ids.filtered(lambda c: c.name.startswith('LDL CHOLESTEROL'))
        self.assertFalse(ldl.acs_is_python_compute)

    # ---- lipids ------------------------------------------------------------------

    def test_lipid_values(self):
        test = self._configured('AC Lipid Values', self.LIPID)
        res = self._calc(test, self.LIPID_IN)
        self.assertEqual(res['LDL CHOLESTEROL(calculated)'], '3.13')      # 5.2 - 1.3 - 1.7/2.2
        self.assertEqual(res['VLDL CHOLESTEROL(calculated)'], '0.77')     # 1.7/2.2
        self.assertEqual(res['NON-HDL CHOLESTEROL(calculated)'], '3.90')  # 5.2 - 1.3
        self.assertEqual(res['TC/HDL RATIO'], '4.0')                      # 5.2/1.3
        self.assertEqual(res['LDL/HDL RATIO'], '2.4')                     # 3.127/1.3
        self.assertEqual(res['TRIGS/HDL RATIO'], '1.31')                  # 1.7/1.3

    def test_friedewald_in_mg_dl(self):
        params = [(n, 'mg/dl' if u == 'mmol/L' else u) for n, u in self.LIPID]
        test = self._configured('AC Lipid mgdl', params)
        res = self._calc(test, {'TOTAL CHOLESTEROL': '200', 'TRIGLYCERIDES': '150', 'HDL CHOLESTEROL': '50'})
        self.assertEqual(res['LDL CHOLESTEROL(calculated)'], '120.00')    # 200 - 50 - 150/5
        self.assertEqual(res['VLDL CHOLESTEROL(calculated)'], '30.00')

    def test_high_triglycerides_blank_ldl_but_not_non_hdl(self):
        test = self._configured('AC High TG', self.LIPID)
        res = self._calc(test, dict(self.LIPID_IN, TRIGLYCERIDES='5.0'))
        self.assertEqual(res['LDL CHOLESTEROL(calculated)'], '')
        self.assertEqual(res['LDL/HDL RATIO'], '')
        self.assertEqual(res['NON-HDL CHOLESTEROL(calculated)'], '3.90')
        self.assertEqual(res['TC/HDL RATIO'], '4.0')

    def test_missing_input_leaves_derived_blank(self):
        test = self._configured('AC Missing', self.LIPID)
        res = self._calc(test, {'TOTAL CHOLESTEROL': '5.2', 'TRIGLYCERIDES': '1.7'})
        for name in ('LDL CHOLESTEROL(calculated)', 'NON-HDL CHOLESTEROL(calculated)', 'TC/HDL RATIO',
                     'LDL/HDL RATIO', 'TRIGS/HDL RATIO'):
            self.assertEqual(res[name], '', name)
        self.assertEqual(res['VLDL CHOLESTEROL(calculated)'], '0.77')   # needs only triglycerides

    def test_zero_hdl_does_not_divide_by_zero(self):
        test = self._configured('AC Zero', self.LIPID)
        res = self._calc(test, dict(self.LIPID_IN, **{'HDL CHOLESTEROL': '0'}))
        self.assertEqual(res['TC/HDL RATIO'], '')
        self.assertEqual(res['TRIGS/HDL RATIO'], '')

    def test_non_numeric_input_is_treated_as_missing(self):
        test = self._configured('AC Text', self.LIPID)
        res = self._calc(test, dict(self.LIPID_IN, **{'HDL CHOLESTEROL': 'haemolysed'}))
        self.assertEqual(res['TC/HDL RATIO'], '')

    def test_comma_decimal_is_read(self):
        test = self._configured('AC Comma', self.LIPID)
        res = self._calc(test, dict(self.LIPID_IN, **{'TOTAL CHOLESTEROL': '5,2'}))
        self.assertEqual(res['NON-HDL CHOLESTEROL(calculated)'], '3.90')

    # ---- eGFR ----------------------------------------------------------------------

    EGFR = [('CREATININE', 'umol/L'), ('ESTIMATED GFR (MDRD)', 'ml/min/1.73m^2')]

    def test_egfr_mdrd_male_and_female(self):
        test = self._configured('AC eGFR', self.EGFR)
        # 175 * (100/88.4)^-1.154 * 50^-0.203
        self.assertEqual(self._calc(test, {'CREATININE': '100'}, self.male)['ESTIMATED GFR (MDRD)'], '68.6')
        self.assertEqual(self._calc(test, {'CREATININE': '100'}, self.female)['ESTIMATED GFR (MDRD)'], '50.9')

    def test_egfr_in_a_renal_panel_with_other_parameters(self):
        test = self._configured('AC RFT', [('UREA', 'mmol/L'), ('SODIUM', 'mmol/L'), ('CREATININE', 'umol/L'),
                                           ('ESTIMATED GFR (MDRD)/Schwartz equation(paeds)', 'ml/min/1.73m^2')])
        res = self._calc(test, {'UREA': '5', 'CREATININE': '100'}, self.male)
        self.assertEqual(res['ESTIMATED GFR (MDRD)/Schwartz equation(paeds)'], '68.6')

    def test_egfr_creatinine_in_mg_dl(self):
        test = self._configured('AC eGFR mgdl', [('CREATININE', 'mg/dl'), ('ESTIMATED GFR (MDRD)', 'x')])
        self.assertEqual(self._calc(test, {'CREATININE': '1.1312'}, self.male)['ESTIMATED GFR (MDRD)'], '68.6')

    def test_egfr_not_calculated_for_children_or_unknown_sex(self):
        test = self._configured('AC eGFR guard', self.EGFR)
        child = self._patient('AC Child', 'male', 10)
        self.assertEqual(self._calc(test, {'CREATININE': '60'}, child)['ESTIMATED GFR (MDRD)'], '')
        other = self._patient('AC Other', 'other', 50)
        self.assertEqual(self._calc(test, {'CREATININE': '100'}, other)['ESTIMATED GFR (MDRD)'], '')
        no_birthday = self.env['hms.patient'].create({'name': 'AC No DOB', 'gender': 'male'})
        self.assertEqual(self._calc(test, {'CREATININE': '100'}, no_birthday)['ESTIMATED GFR (MDRD)'], '')

    def test_egfr_age_uses_the_whole_years_of_the_patient(self):
        test = self._configured('AC eGFR age', self.EGFR)
        just_18 = self._patient('AC Eighteen', 'male', 18)
        almost_18 = self._patient('AC Almost', 'male', 18, extra_days=-30)
        self.assertNotEqual(self._calc(test, {'CREATININE': '90'}, just_18)['ESTIMATED GFR (MDRD)'], '')
        self.assertEqual(self._calc(test, {'CREATININE': '90'}, almost_18)['ESTIMATED GFR (MDRD)'], '')

    # ---- urine ratios, BUN/Cr, A/G -------------------------------------------------

    UACR = [('MICROALBUMIN URINE', 'mg/dl'), ('CREATININE URINE', 'mmol/L'),
            ('MICROALBUMIN/CREATININE RATIO (ACR) URINE', '')]

    def test_acr_matches_the_reference_example(self):
        test = self._configured('AC UACR', self.UACR)
        res = self._calc(test, {'MICROALBUMIN URINE': '0.986', 'CREATININE URINE': '1.662'})
        self.assertEqual(res['MICROALBUMIN/CREATININE RATIO (ACR) URINE'], '53')   # 52.5 mg/g

    def test_acr_keeps_a_decimal_when_small(self):
        test = self._configured('AC UACR small', self.UACR)
        res = self._calc(test, {'MICROALBUMIN URINE': '0.1', 'CREATININE URINE': '10'})
        self.assertEqual(res['MICROALBUMIN/CREATININE RATIO (ACR) URINE'], '0.9')

    def test_acr_other_creatinine_units(self):
        for unit, value in (('umol/L', '1662'), ('mg/dl', '18.80')):
            params = [('MICROALBUMIN URINE', 'mg/dl'), ('CREATININE URINE', unit),
                      ('MICROALBUMIN/CREATININE RATIO (ACR) URINE', '')]
            test = self._configured('AC UACR %s' % unit, params)
            res = self._calc(test, {'MICROALBUMIN URINE': '0.986', 'CREATININE URINE': value})
            self.assertEqual(res['MICROALBUMIN/CREATININE RATIO (ACR) URINE'], '53', unit)

    def test_acr_blank_without_creatinine(self):
        test = self._configured('AC UACR none', self.UACR)
        res = self._calc(test, {'MICROALBUMIN URINE': '5'})
        self.assertEqual(res['MICROALBUMIN/CREATININE RATIO (ACR) URINE'], '')

    def test_protein_creatinine_ratio(self):
        test = self._configured('AC UPCR', [
            ('Protein, urine by Pyrogallol red Method', 'mg/L'),
            ('Creatinine, Urine by Jaffe Method', 'mmol/L'), ('Protein / Creatinine Ratio', 'mg/mmol')])
        res = self._calc(test, {'Protein, urine by Pyrogallol red Method': '150',
                                'Creatinine, Urine by Jaffe Method': '10'})
        self.assertEqual(res['Protein / Creatinine Ratio'], '15.0')

    def test_bun_creatinine_parameter_is_added_once_and_calculated(self):
        test = self._configured('AC RFT2', [('UREA', 'mmol/L'), ('CREATININE', 'umol/L')])
        names = test.critearea_ids.mapped('name')
        self.assertEqual(names.count('BUN/CREATININE RATIO'), 1)
        self.env['lab.test.critearea']._mp_apply_standard_formulas(test)
        self.assertEqual(test.critearea_ids.mapped('name').count('BUN/CREATININE RATIO'), 1)
        res = self._calc(test, {'UREA': '5', 'CREATININE': '80'})
        self.assertEqual(res['BUN/CREATININE RATIO'], '15.5')     # 5*2.801 / (80/88.4)

    def test_bun_creatinine_not_added_without_both_inputs(self):
        test = self._configured('AC Urea only', [('UREA', 'mmol/L')])
        self.assertNotIn('BUN/CREATININE RATIO', test.critearea_ids.mapped('name'))

    def test_existing_bun_creatinine_parameter_is_used_not_duplicated(self):
        test = self._test('AC RFT3', [('UREA', 'mmol/L'), ('CREATININE', 'umol/L'), ('BUN/Creatinine Ratio', 'Ratio')])
        self.env['lab.test.critearea']._mp_apply_standard_formulas(test)
        self.assertEqual(len(test.critearea_ids), 3)
        self.assertEqual(self._calc(test, {'UREA': '5', 'CREATININE': '80'})['BUN/Creatinine Ratio'], '15.5')

    AG = [('TOTAL PROTEIN', 'g/L'), ('ALBUMIN', 'g/L'), ('GLOBULIN(calculated)', 'g/L'),
          ('ALBUMIN/GLOBULIN RATIO(A/G ratio)', 'Ratio')]

    def test_globulin_and_ag_ratio(self):
        test = self._configured('AC LFT', self.AG)
        res = self._calc(test, {'TOTAL PROTEIN': '72', 'ALBUMIN': '42'})
        self.assertEqual(res['GLOBULIN(calculated)'], '30.0')
        self.assertEqual(res['ALBUMIN/GLOBULIN RATIO(A/G ratio)'], '1.40')

    def test_ag_ratio_settles_whatever_the_line_order(self):
        test = self._configured('AC LFT order', self.AG)
        ratio = test.critearea_ids.filtered(lambda c: c.name.startswith('ALBUMIN/GLOBULIN'))
        ratio.sequence = 1   # the ratio line now comes before the globulin it depends on
        res = self._calc(test, {'TOTAL PROTEIN': '72', 'ALBUMIN': '42'})
        self.assertEqual(res['ALBUMIN/GLOBULIN RATIO(A/G ratio)'], '1.40')

    def test_ag_ratio_without_globulin_parameter(self):
        test = self._configured('AC SPE', [('PROTEIN (BIURET) (D)', 'gm/dl'), ('ALBUMIN', 'gm/dl'), ('A/G RATIO', 'gm/dl')])
        res = self._calc(test, {'PROTEIN (BIURET) (D)': '7.2', 'ALBUMIN': '4.2'})
        self.assertEqual(res['A/G RATIO'], '1.40')

    def test_ag_blank_when_albumin_exceeds_total_protein(self):
        test = self._configured('AC LFT bad', self.AG)
        res = self._calc(test, {'TOTAL PROTEIN': '40', 'ALBUMIN': '42'})
        self.assertEqual(res['GLOBULIN(calculated)'], '')
        self.assertEqual(res['ALBUMIN/GLOBULIN RATIO(A/G ratio)'], '')

    def test_formulas_are_skipped_when_input_units_do_not_match(self):
        # total protein in g/dL but albumin in g/L: A/G from these would be wrong
        test = self._configured('AC Mixed units', [('TOTAL PROTEIN', 'g/dL'), ('ALBUMIN', 'g/L'), ('A:G RATIO', 'x')])
        ratio = test.critearea_ids.filtered(lambda c: c.name == 'A:G RATIO')
        self.assertFalse(ratio.acs_is_python_compute)
        self.assertFalse(ratio.mp_is_auto_calc)
        # creatinine in an unknown unit
        egfr = self._configured('AC Odd creatinine', [('CREATININE', 'mmol/L'), ('ESTIMATED GFR (MDRD)', 'x')])
        self.assertFalse(egfr.critearea_ids.filtered(lambda c: c.name.startswith('ESTIMATED')).acs_is_python_compute)
        # lipids in mixed families
        lipid = self._configured('AC Mixed lipids', [('TOTAL CHOLESTEROL', 'mmol/L'), ('HDL CHOLESTEROL', 'mg/dl'),
                                                     ('TC/HDL RATIO', 'Ratio')])
        self.assertFalse(lipid.critearea_ids.filtered(lambda c: c.name == 'TC/HDL RATIO').acs_is_python_compute)

    # ---- instant calculation (the form's onchange) ----------------------------------

    def test_derived_values_appear_as_inputs_are_typed(self):
        test = self._configured('AC Instant', self.LIPID)
        step1 = self._instant(test, {'TOTAL CHOLESTEROL': '5.2'})
        self.assertEqual(step1['NON-HDL CHOLESTEROL(calculated)'], '')
        step2 = self._instant(test, {'TOTAL CHOLESTEROL': '5.2', 'HDL CHOLESTEROL': '1.3'})
        self.assertEqual(step2['NON-HDL CHOLESTEROL(calculated)'], '3.90')
        self.assertEqual(step2['TC/HDL RATIO'], '4.0')
        self.assertEqual(step2['LDL CHOLESTEROL(calculated)'], '')
        step3 = self._instant(test, self.LIPID_IN)
        self.assertEqual(step3['LDL CHOLESTEROL(calculated)'], '3.13')

    def test_changing_an_input_updates_and_clearing_it_blanks_the_derived_value(self):
        test = self._configured('AC Instant 2', self.LIPID)
        self.assertEqual(self._instant(test, self.LIPID_IN)['NON-HDL CHOLESTEROL(calculated)'], '3.90')
        self.assertEqual(self._instant(test, dict(self.LIPID_IN, **{'HDL CHOLESTEROL': '1.0'}))
                         ['NON-HDL CHOLESTEROL(calculated)'], '4.20')
        self.assertEqual(self._instant(test, dict(self.LIPID_IN, **{'HDL CHOLESTEROL': ''}))
                         ['NON-HDL CHOLESTEROL(calculated)'], '')

    def test_instant_egfr_uses_the_patient(self):
        test = self._configured('AC Instant eGFR', self.EGFR)
        self.assertEqual(self._instant(test, {'CREATININE': '100'}, self.female)['ESTIMATED GFR (MDRD)'], '50.9')

    def test_derived_lines_get_their_high_low_flag(self):
        test = self._test('AC Flag', [('TOTAL CHOLESTEROL', 'mmol/L'), ('HDL CHOLESTEROL', 'mmol/L'),
                                      ('TC/HDL RATIO', 'Ratio')])
        self.env['lab.test.critearea']._mp_apply_standard_formulas(test)
        vals = self._result_vals(test, {'TOTAL CHOLESTEROL': '6', 'HDL CHOLESTEROL': '1'})
        for cmd in vals['critearea_ids']:
            cmd[2]['normal_range'] = '1 - 2'
        record = self.env['patient.laboratory.test'].new(vals)
        record._onchange_critearea_ids_auto_calc()
        ratio = record.critearea_ids.filtered(lambda l: l.name == 'TC/HDL RATIO')
        self.assertEqual(ratio.result, '6.0')
        self.assertEqual(ratio.result_type, 'high')

    def test_compute_lines_button_and_done_use_the_same_engine(self):
        test = self._configured('AC Button', self.LIPID)
        result = self._result(test, self.LIPID_IN)
        result.acs_python_compute_code()
        self.assertEqual(result.critearea_ids.filtered(lambda l: l.name == 'TC/HDL RATIO').result, '4.0')

    def test_broken_formula_is_quiet_while_typing_but_reported_by_the_button(self):
        test = self._test('AC Broken', [('A', 'x'), ('B', 'x')])
        a, b = test.critearea_ids
        a.write({'acs_code': 'A'})
        b.write({'acs_is_python_compute': True, 'acs_python_code': "result = 1 / 0"})
        result = self._result(test, {'A': '1'})
        self.assertEqual(self._instant(test, {'A': '1'})['B'], '')
        with self.assertRaises(UserError):
            result.acs_python_compute_code()

    def test_legacy_python_compute_code_still_works(self):
        test = self._test('AC Legacy', [('A', 'x'), ('B', 'x')])
        a, b = test.critearea_ids
        a.write({'acs_code': 'A'})
        b.write({'acs_is_python_compute': True,
                 'acs_python_code': "result = str(lines.get('A', 0) * 2)"})
        self.assertEqual(self._calc(test, {'A': '4'})['B'], '8.0')

    # ---- results already in progress and the screen --------------------------------

    def test_draft_results_created_before_get_the_formulas(self):
        test = self._test('AC Backfill', self.LIPID)
        result = self._result(test, self.LIPID_IN)      # lines copied while nothing was configured
        self.assertFalse(result.critearea_ids.filtered('acs_is_python_compute'))
        self.env['lab.test.critearea']._mp_apply_standard_formulas(test)
        self.assertTrue(result.critearea_ids.filtered(lambda l: l.name == 'TC/HDL RATIO').acs_is_python_compute)
        result._mp_compute_lines()
        self.assertEqual(result.critearea_ids.filtered(lambda l: l.name == 'TC/HDL RATIO').result, '4.0')

    def test_done_results_are_not_touched(self):
        test = self._test('AC Done', self.LIPID)
        result = self._result(test, self.LIPID_IN)
        result.with_context(bypass_sample_check=True).write({'state': 'done'})
        self.env['lab.test.critearea']._mp_apply_standard_formulas(test)
        self.assertFalse(result.critearea_ids.filtered('acs_is_python_compute'))

    def test_calculated_flag_follows_real_code_only(self):
        test = self._configured('AC Flag2', self.LIPID)
        by_name = {c.name: c for c in test.critearea_ids}
        self.assertTrue(by_name['TC/HDL RATIO'].mp_is_auto_calc)
        self.assertFalse(by_name['TOTAL CHOLESTEROL'].mp_is_auto_calc)
        by_name['TOTAL CHOLESTEROL'].write({'acs_is_python_compute': True, 'acs_python_code': '# only a comment'})
        self.assertFalse(by_name['TOTAL CHOLESTEROL'].mp_is_auto_calc)

    def test_result_column_is_read_only_for_calculated_lines(self):
        arch = self.env['patient.laboratory.test'].get_view(
            self.env.ref('acs_laboratory.patient_laboratory_test_view').id)['arch']
        self.assertIn('mp_is_auto_calc', arch)
        self.assertIn('readonly="mp_is_auto_calc"', arch)
        self.assertIn('force_save', arch)   # without it the calculated values are lost on Save
