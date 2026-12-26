{
    'name': 'MP Lab Auto Calculations',
    'version': '19.0.1.0.0',
    'category': 'Medical',
    'summary': 'Derived lab parameters (LDL, eGFR, ACR, ratios...) calculated as soon as their inputs are entered',
    'description': """
Lab Auto Calculations
=====================
Derived parameters of a lab result are recalculated immediately when the
values they depend on are typed in, instead of only when "Compute Lines" is
pressed or the result is marked Done.

Standard formulas, installed on the matching parameters of every lab test
(found by parameter name, not by test name):

* LDL cholesterol (Friedewald), VLDL, Non-HDL, TC/HDL, LDL/HDL and TG/HDL ratios
* Estimated GFR (MDRD, 4-variable, Levey 2006), adults only
* Urine albumin/creatinine ratio (ACR) and protein/creatinine ratio (PCR)
* BUN/Creatinine ratio (adds the parameter to tests that have urea and creatinine)
* Calculated globulin and the albumin/globulin (A/G) ratio

The formulas are ordinary "Python Compute" code on the parameter, so they can be
read and adjusted under Laboratory > Configuration > Lab Tests. Code that was
written by hand is never overwritten.

Formulas can also use the patient's age_years, age_days and gender, and the unit
(uoms) of every input.
""",
    'author': 'MobiPine Limited',
    'website': 'https://mobipine.com',
    'depends': ['acs_laboratory'],
    'data': [
        'views/laboratory_patient_test_views.xml',
    ],
    'post_init_hook': 'post_init_hook',
    'installable': True,
    'application': False,
    'license': 'LGPL-3',
}
