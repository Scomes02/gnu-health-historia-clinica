from trytond.pool import Pool

from . import health_hcop


def register():
    Pool.register(
        health_hcop.PatientDisease,
        module='z_health_hcop',
        type_='model',
    )
