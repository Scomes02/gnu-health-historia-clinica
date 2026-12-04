from trytond.pool import Pool
from . import health_historia_clinica
from . import buscar


def register():
    Pool.register(
        health_historia_clinica.Patient,
        health_historia_clinica.PatientEvaluation,
        health_historia_clinica.PatientFamilyDiseases,
        health_historia_clinica.PatientDisease,
        health_historia_clinica.PatientMedication,
        health_historia_clinica.PrescriptionOrder,
        health_historia_clinica.Vaccination,
        buscar.BuscarInicio,
        module='z_health_historia_clinica', type_='model')
    Pool.register(
        buscar.BuscarPaciente,
        module='z_health_historia_clinica', type_='wizard')
