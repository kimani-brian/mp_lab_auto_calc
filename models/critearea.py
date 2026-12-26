import logging
import re

from odoo import api, fields, models

from . import formulas

_logger = logging.getLogger(__name__)


def normalise(name):
    return re.sub(r'\s+', ' ', (name or '').strip().lower())


def has_code(code):
    """True if the Python code has at least one line that is not blank or a comment."""
    return any(line.strip() and not line.strip().startswith('#') for line in (code or '').splitlines())


def is_managed(code):
    return (code or '').lstrip().startswith(formulas.MARKER)


class LabTestCritearea(models.Model):
    _inherit = 'lab.test.critearea'

    mp_is_auto_calc = fields.Boolean(
        string='Calculated', compute='_compute_mp_is_auto_calc',
        help='The result of this parameter is calculated from other parameters.')

    @api.depends('acs_is_python_compute', 'acs_python_code', 'display_type')
    def _compute_mp_is_auto_calc(self):
        for line in self:
            line.mp_is_auto_calc = bool(
                line.acs_is_python_compute and not line.display_type and has_code(line.acs_python_code))

    # ------------------------------------------------------------------
    # Installing the standard formulas on the lab test parameters
    # ------------------------------------------------------------------

    @api.model
    def _mp_apply_standard_formulas(self, tests=None):
        """Wire up the standard formulas on the parameters of `tests` (all lab tests by default).

        Parameters are found by name inside each test. Inputs get a code, the derived
        parameters get the formula. Hand-written code is never replaced. Safe to run again.
        """
        Test = self.env['acs.lab.test']
        tests = tests if tests is not None else Test.with_context(active_test=False).search([])
        done = {'tests': 0, 'formulas': 0}
        for test in tests:
            applied = test._mp_configure_formulas()
            if applied:
                done['tests'] += 1
            done['formulas'] += applied
        self._mp_backfill_draft_results(tests)
        _logger.info("mp_lab_auto_calc: configured %s formulas on %s tests", done['formulas'], done['tests'])
        return done

    @api.model
    def _mp_backfill_draft_results(self, tests):
        """Results still in draft were created before the formulas existed; give their lines the same setup."""
        Result = self.env['patient.laboratory.test']
        for result in Result.search([('state', '=', 'draft'), ('test_id', 'in', tests.ids)]):
            config = result.test_id.critearea_ids.filtered(lambda c: not c.display_type)
            for line in result.critearea_ids.filtered(lambda l: not l.display_type):
                same = config.filtered(lambda c: c.name == line.name)
                if len(same) != 1:
                    continue
                vals = {}
                for field in ('acs_code', 'acs_is_python_compute', 'acs_python_code'):
                    if line[field] != same[field]:
                        vals[field] = same[field]
                if vals:
                    line.write(vals)


class LabTest(models.Model):
    _inherit = 'acs.lab.test'

    def _mp_configure_formulas(self):
        self.ensure_one()
        Criteria = self.env['lab.test.critearea']
        params = self.critearea_ids.filtered(lambda p: not p.display_type)
        roles = {}
        for role, regex in formulas.ROLES.items():
            found = params.filtered(lambda p: re.match(regex, normalise(p.name)))
            if len(found) == 1:
                roles[role] = found

        if {'UREA', 'CREAT'} <= set(roles) and not params.filtered(
                lambda p: re.match(r'^bun ?/ ?creatinine ratio$', normalise(p.name))):
            params |= self._mp_create_bun_creatinine_parameter()

        applied = 0
        managed_outputs = Criteria
        for formula in formulas.FORMULAS:
            outs = params.filtered(lambda p: re.match(formula['out'], normalise(p.name)))
            if len(outs) != 1:
                continue
            out = outs
            needs = set(formula['needs'])
            if not needs <= set(roles):
                continue
            if formula.get('needs_any') and not (set(formula['needs_any']) & set(roles)):
                continue
            used = needs | (set(formula.get('needs_any', ())) & set(roles))
            if any(roles[r].acs_code and roles[r].acs_code != r for r in used):
                _logger.warning("mp_lab_auto_calc: %s keeps its own parameter codes, skipping %s",
                                self.name, formula['key'])
                continue
            if out.acs_python_code and has_code(out.acs_python_code) and not is_managed(out.acs_python_code):
                continue  # hand-written formula
            uoms = {r: roles[r].lab_uom_id.name or '' for r in used}
            if not formulas.UNIT_RULES[formula['key']](uoms):
                _logger.warning("mp_lab_auto_calc: %s: units of %s do not suit the %s formula, skipped",
                                self.name, sorted(uoms.items()), formula['key'])
                continue
            if not self._mp_can_write(out, roles, used):
                continue
            for role in used:
                if roles[role].acs_code != role:
                    roles[role].write({'acs_code': role})
            vals = {'acs_is_python_compute': True, 'acs_python_code': formula['code']}
            out_role = next((r for r, p in roles.items() if p == out), None)
            if out_role and out.acs_code != out_role:
                vals['acs_code'] = out_role
            if any(out[f] != v for f, v in vals.items()):
                out.write(vals)
            managed_outputs |= out
            applied += 1

        # an input flagged "Python Compute" with only the unedited stub could not be typed into
        for param in params - managed_outputs:
            if param.acs_is_python_compute and not has_code(param.acs_python_code):
                param.write({'acs_is_python_compute': False})
        return applied

    def _mp_can_write(self, out, roles, used):
        """The base module refuses to save a quantitative parameter without a valid detail line."""
        for param in out | self.env['lab.test.critearea'].concat(*[roles[r] for r in used]):
            if param.result_value_type == 'quantitative' and (
                    not param.range_line_ids or any(line.age <= 0 for line in param.range_line_ids)):
                _logger.warning("mp_lab_auto_calc: %s / %s has no valid test detail line, skipped",
                                self.name, param.name)
                return False
        return True

    def _mp_create_bun_creatinine_parameter(self):
        self.ensure_one()
        spec = formulas.BUN_CREAT_PARAMETER
        uom = self.env['acs.lab.test.uom'].search([('name', '=ilike', spec['uom'])], limit=1)
        param = self.env['lab.test.critearea'].create({
            'test_id': self.id,
            'name': spec['name'],
            'sequence': max(self.critearea_ids.mapped('sequence') or [0]) + 10,
            'lab_uom_id': uom.id or False,
            'result_value_type': 'quantitative',
            'range_line_ids': [(0, 0, {'normal_range': spec['reference']})],
        })
        return param
