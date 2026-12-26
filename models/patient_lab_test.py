import logging

from dateutil.relativedelta import relativedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.tools.safe_eval import safe_eval

from .critearea import has_code

_logger = logging.getLogger(__name__)

MAX_PASSES = 4


def to_float(value):
    try:
        return float(str(value).strip().replace(',', '.'))
    except (TypeError, ValueError):
        return None


class PatientLabTest(models.Model):
    _inherit = 'patient.laboratory.test'

    def _mp_calc_context(self):
        """Patient facts a formula may use, taken at the test date."""
        self.ensure_one()
        patient = self.patient_id
        reference = fields.Datetime.to_datetime(self.date_analysis or fields.Datetime.now()).date()
        birthday = patient.birthday
        return {
            'age_years': relativedelta(reference, birthday).years if birthday else None,
            'age_days': (reference - birthday).days if birthday else None,
            'gender': patient.gender or '',
        }

    def _mp_compute_lines(self, raise_errors=False):
        """Recalculate the derived lines of this result from the values entered so far.

        A derived line whose inputs are missing is cleared. Runs a few passes so a line
        that depends on another derived line (e.g. A/G ratio on globulin) settles.
        """
        self.ensure_one()
        lines = self.critearea_ids.filtered(lambda l: not l.display_type)
        calc_lines = lines.filtered(lambda l: l.acs_is_python_compute and has_code(l.acs_python_code))
        if not calc_lines:
            return self.env['lab.test.critearea']
        context = self._mp_calc_context()
        changed = self.env['lab.test.critearea']
        for _pass in range(MAX_PASSES):
            moved = False
            coded = lines.filtered('acs_code')
            values = {str(l.acs_code): to_float(l.result) for l in coded}
            legacy = {key: (0 if value is None else value) for key, value in values.items()}
            uoms = {str(l.acs_code): (l.lab_uom_id.name or '') for l in coded}
            for line in calc_lines:
                new = self._mp_run_formula(line, dict(
                    context, lines=dict(legacy), values=dict(values), uoms=dict(uoms)), raise_errors)
                if new != (line.result or ''):
                    line.result = new
                    line.onchange_result()
                    changed |= line
                    moved = True
                    if line.acs_code:
                        values[str(line.acs_code)] = to_float(new)
                        legacy[str(line.acs_code)] = to_float(new) or 0
            if not moved:
                break
        return changed

    def _mp_run_formula(self, line, eval_context, raise_errors):
        eval_context.update(result=line.result, precision=None)
        try:
            safe_eval(line.acs_python_code, eval_context, mode='exec')
        except Exception as error:  # a formula is user-editable code
            if raise_errors:
                raise UserError(_("Error in calculation for %(name)s: %(error)s",
                                  name=line.acs_code or line.name, error=error)) from error
            _logger.warning("Auto calculation of %s failed: %s", line.name, error)
            return ''
        return self._mp_format_result(eval_context.get('result'), eval_context.get('precision'))

    @api.model
    def _mp_format_result(self, result, precision):
        if result is None or result is False or result == '':
            return ''
        if isinstance(result, (int, float)) and precision is not None:
            return '%.*f' % (precision, result)
        return str(result)

    def acs_python_compute_code(self):
        """"Compute Lines" button and Done: same engine as the instant calculation, errors are shown."""
        for test in self:
            test._mp_compute_lines(raise_errors=True)
        return True

    @api.onchange('critearea_ids')
    def _onchange_critearea_ids_auto_calc(self):
        for test in self:
            test._mp_compute_lines()
