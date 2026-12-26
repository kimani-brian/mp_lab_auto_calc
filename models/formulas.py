"""Standard lab formulas.

Each formula is "Python Compute" code stored on the parameter, run with:

* ``values``     {code: float or None}  numeric result of every coded parameter of the test
* ``uoms``       {code: str}            unit of measure of every coded parameter
* ``age_years``  whole years at the test date, or None
* ``age_days``   days at the test date, or None
* ``gender``     'male', 'female', 'other' or ''
* ``precision``  decimals of the result (set it; default keeps the plain number)
* ``result``     set it to the number, or to None while an input is missing

The first line of the code is a marker that tells the module the code is its own,
so it can be upgraded later while hand-written code is left alone.
"""

MARKER = '# mp_lab_auto_calc:'

# Parameter (by normalised name) -> role code used by the formulas
ROLES = {
    'CHOL': r'^total cholesterol$',
    'HDL': r'^hdl cholesterol$',
    'TG': r'^triglycerides$',
    'CREAT': r'^creatinine$',
    'UREA': r'^urea$',
    'ALB': r'^albumin$',
    'TP': r'^(total protein|protein \(biuret\)( \(d\))?)$',
    'UALB': r'^microalbumin urine$',
    'UCREA': r'^creatinine,? urine.*$',
    'UPROT': r'^protein, urine by pyrogallol red method$',
    'GLOB': r'^globulin ?\(calc(ulated)?\)$',
}

LDL = """# mp_lab_auto_calc:ldl:v1
# LDL cholesterol (Friedewald) = total cholesterol - HDL - triglycerides / 2.2   (mmol/L)
# In mg/dL the divisor is 5. Not valid when triglycerides are above 4.5 mmol/L (400 mg/dL).
chol, hdl, tg = values.get('CHOL'), values.get('HDL'), values.get('TG')
result = None
precision = 2
if chol is not None and hdl is not None and tg is not None and tg >= 0:
    mgdl = 'mg' in uoms.get('TG', '').lower()
    if tg <= (400.0 if mgdl else 4.5):
        ldl = chol - hdl - tg / (5.0 if mgdl else 2.2)
        if ldl >= 0:
            result = ldl
"""

VLDL = """# mp_lab_auto_calc:vldl:v1
# VLDL cholesterol = triglycerides / 2.2   (mmol/L); triglycerides / 5 in mg/dL
tg = values.get('TG')
result = None
precision = 2
if tg is not None and tg >= 0:
    result = tg / (5.0 if 'mg' in uoms.get('TG', '').lower() else 2.2)
"""

NON_HDL = """# mp_lab_auto_calc:non_hdl:v1
# Non-HDL cholesterol = total cholesterol - HDL
chol, hdl = values.get('CHOL'), values.get('HDL')
result = None
precision = 2
if chol is not None and hdl is not None and chol >= hdl:
    result = chol - hdl
"""

TC_HDL = """# mp_lab_auto_calc:tc_hdl:v1
# Total cholesterol / HDL ratio
chol, hdl = values.get('CHOL'), values.get('HDL')
result = None
precision = 1
if chol is not None and hdl:
    result = chol / hdl
"""

LDL_HDL = """# mp_lab_auto_calc:ldl_hdl:v1
# LDL / HDL ratio, with LDL from the Friedewald formula (see the LDL parameter)
chol, hdl, tg = values.get('CHOL'), values.get('HDL'), values.get('TG')
result = None
precision = 1
if chol is not None and hdl and tg is not None and tg >= 0:
    mgdl = 'mg' in uoms.get('TG', '').lower()
    if tg <= (400.0 if mgdl else 4.5):
        ldl = chol - hdl - tg / (5.0 if mgdl else 2.2)
        if ldl >= 0:
            result = ldl / hdl
"""

TG_HDL = """# mp_lab_auto_calc:tg_hdl:v1
# Triglycerides / HDL ratio
tg, hdl = values.get('TG'), values.get('HDL')
result = None
precision = 2
if tg is not None and hdl:
    result = tg / hdl
"""

EGFR = """# mp_lab_auto_calc:egfr:v1
# Estimated GFR, MDRD 4-variable equation (Levey 2006, standardised creatinine), mL/min/1.73 m2
#   eGFR = 175 x creatinine(mg/dL)^-1.154 x age^-0.203 x 0.742 (if female)
# Creatinine is taken in umol/L (divided by 88.4) or mg/dL. Adults only (18+): MDRD is not valid for
# children. Race is left out (it is optional in the MDCalc equation).
cr = values.get('CREAT')
result = None
precision = 1
if cr and cr > 0 and age_years is not None and age_years >= 18 and gender in ('male', 'female'):
    scr = cr if 'mg' in uoms.get('CREAT', '').lower() else cr / 88.4
    result = 175.0 * scr ** -1.154 * age_years ** -0.203 * (0.742 if gender == 'female' else 1.0)
"""

ACR = """# mp_lab_auto_calc:acr:v1
# Urine albumin / creatinine ratio in mg albumin per g creatinine (ScyMed: ACR mg/g = ACR mg/mmol / 0.113).
# Albumin in mg/dL or mg/L; creatinine in mmol/L, umol/L or mg/dL.
alb, cr = values.get('UALB'), values.get('UCREA')
result = None
precision = 0
if alb is not None and cr and cr > 0:
    alb_mg_l = alb * 10.0 if 'dl' in uoms.get('UALB', '').lower() else alb
    cru = uoms.get('UCREA', '').lower()
    if 'mmol' in cru:
        cr_mmol = cr
    elif 'umol' in cru or 'µmol' in cru:
        cr_mmol = cr / 1000.0
    elif 'mg' in cru:
        cr_mmol = cr * 10.0 / 113.12
    else:
        cr_mmol = None
    if cr_mmol:
        result = alb_mg_l / cr_mmol / 0.113
        if result < 10:
            precision = 1
"""

PCR = """# mp_lab_auto_calc:pcr:v1
# Urine protein / creatinine ratio in mg per mmol: protein (mg/L) / creatinine (mmol/L)
prot, cr = values.get('UPROT'), values.get('UCREA')
result = None
precision = 1
if prot is not None and cr and cr > 0 and 'mmol' in uoms.get('UCREA', '').lower():
    result = prot / cr
"""

BUN_CREAT = """# mp_lab_auto_calc:bun_creat:v1
# BUN / creatinine ratio, both in mg/dL: BUN = urea (mmol/L) x 2.801, creatinine = umol/L / 88.4
urea, cr = values.get('UREA'), values.get('CREAT')
result = None
precision = 1
if urea is not None and cr and cr > 0 and 'mmol' in uoms.get('UREA', '').lower():
    scr = cr if 'mg' in uoms.get('CREAT', '').lower() else cr / 88.4
    result = (urea * 2.801) / scr
"""

GLOBULIN = """# mp_lab_auto_calc:globulin:v1
# Globulin (calculated) = total protein - albumin
tp, alb = values.get('TP'), values.get('ALB')
result = None
precision = 1
if tp is not None and alb is not None and tp >= alb:
    result = tp - alb
"""

AG_RATIO = """# mp_lab_auto_calc:ag_ratio:v1
# Albumin / globulin ratio; globulin is the Globulin parameter when present, otherwise total protein - albumin
alb, glob, tp = values.get('ALB'), values.get('GLOB'), values.get('TP')
result = None
precision = 2
if glob is None and tp is not None and alb is not None and tp >= alb:
    glob = tp - alb
if alb is not None and glob:
    result = alb / glob
"""

# key, regex of the derived parameter's name, roles that must exist in the test, code.
# 'needs_any': at least one of these roles must also exist.
FORMULAS = [
    {'key': 'ldl', 'out': r'^ldl cholesterol( ?\(calculated\))?$', 'needs': ('CHOL', 'HDL', 'TG'), 'code': LDL},
    {'key': 'vldl', 'out': r'^vldl cholesterol( ?\(calculated\))?$', 'needs': ('TG',), 'code': VLDL},
    {'key': 'non_hdl', 'out': r'^non-hdl cholesterol( ?\(calculated\))?$', 'needs': ('CHOL', 'HDL'), 'code': NON_HDL},
    {'key': 'tc_hdl', 'out': r'^tc/hdl ratio$', 'needs': ('CHOL', 'HDL'), 'code': TC_HDL},
    {'key': 'ldl_hdl', 'out': r'^ldl/hdl ratio$', 'needs': ('CHOL', 'HDL', 'TG'), 'code': LDL_HDL},
    {'key': 'tg_hdl', 'out': r'^trigs/hdl ratio$', 'needs': ('TG', 'HDL'), 'code': TG_HDL},
    {'key': 'egfr', 'out': r'^estimated gfr \(mdrd\).*$', 'needs': ('CREAT',), 'code': EGFR},
    {'key': 'acr', 'out': r'^microalbumin ?/ ?creatinine ratio \(acr\) urine$', 'needs': ('UALB', 'UCREA'), 'code': ACR},
    {'key': 'pcr', 'out': r'^protein ?/ ?creatinine ratio$', 'needs': ('UPROT', 'UCREA'), 'code': PCR},
    {'key': 'bun_creat', 'out': r'^bun ?/ ?creatinine ratio$', 'needs': ('UREA', 'CREAT'), 'code': BUN_CREAT},
    {'key': 'globulin', 'out': r'^globulin ?\(calc(ulated)?\)$', 'needs': ('TP', 'ALB'), 'code': GLOBULIN},
    {'key': 'ag_ratio', 'out': r'^(albumin ?/ ?globulin ratio.*|a ?[/:] ?g ratio)$', 'needs': ('ALB',), 'needs_any': ('GLOB', 'TP'),
     'code': AG_RATIO},
]

# Parameter added to tests that have urea and creatinine but no BUN/creatinine ratio
BUN_CREAT_PARAMETER = {
    'name': 'BUN/CREATININE RATIO',
    'reference': '10 - 20',
    'uom': 'Ratio',
}


def _unit(uoms, role):
    return (uoms.get(role) or '').lower().replace('\u00b5', 'u').replace(' ', '')


def _family(unit):
    return 'mmol' if 'mmol' in unit else 'mg' if 'mg' in unit else None


def _lipid_units(uoms):
    families = {_family(_unit(uoms, role)) for role in uoms}
    return len(families) == 1 and None not in families


def _same_unit(uoms):
    units = {_unit(uoms, role) for role in ('TP', 'ALB') if role in uoms}
    return len(units) <= 1 and '' not in units


def _creatinine(unit):
    return unit in ('umol/l', 'mg/dl')


# Unit rules checked when a formula is installed: a formula is skipped when the inputs of a
# test are not in units it can handle, so a calculated line never shows a wrong number.
UNIT_RULES = {
    'ldl': _lipid_units, 'vldl': _lipid_units, 'non_hdl': _lipid_units, 'tc_hdl': _lipid_units,
    'ldl_hdl': _lipid_units, 'tg_hdl': _lipid_units,
    'egfr': lambda u: _creatinine(_unit(u, 'CREAT')),
    'acr': lambda u: _unit(u, 'UALB') in ('mg/dl', 'mg/l') and _unit(u, 'UCREA') in ('mmol/l', 'umol/l', 'mg/dl'),
    'pcr': lambda u: _unit(u, 'UPROT') == 'mg/l' and _unit(u, 'UCREA') == 'mmol/l',
    'bun_creat': lambda u: _unit(u, 'UREA') == 'mmol/l' and _creatinine(_unit(u, 'CREAT')),
    'globulin': _same_unit,
    'ag_ratio': _same_unit,
}
