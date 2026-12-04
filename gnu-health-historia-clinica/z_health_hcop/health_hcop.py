from trytond.model import fields
from trytond.pool import PoolMeta


class PatientDisease(metaclass=PoolMeta):
    __name__ = 'gnuhealth.patient.disease'

    hcop = fields.Boolean(
        'HCOP',
        help='Indicates that this condition is part of the HCOP.'
    )
