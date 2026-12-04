import re
from datetime import date, datetime, timedelta

from trytond.model import fields
from trytond.pool import Pool, PoolMeta
from trytond.pyson import Eval, If

# Etiquetas en español para las listas de selección (género, sexo, visita).
ETIQUETAS_ES = {
    'male': 'Masculino', 'female': 'Femenino', 'non-binary': 'No binario',
    'intersex': 'Intersexual', 'other': 'Otro',
}
MOTIVOS_VISITA = {
    'new': 'Nueva condición de salud',
    'followup': 'Seguimiento',
    'well_child': 'Control de niño sano',
    'well_woman': 'Control de salud de la mujer',
    'well_man': 'Control de salud del hombre',
}


def _solo_digitos(valor):
    # Quita puntos, espacios y letras; conserva '%' (comodin de la busqueda).
    if isinstance(valor, str):
        return ''.join(c for c in valor if c.isdigit() or c == '%')
    if isinstance(valor, (list, tuple)):
        return [_solo_digitos(v) for v in valor]
    return valor


def _etiqueta_es(campo, codigo):
    # Devuelve la etiqueta en español de un valor de una lista de selección.
    if not codigo:
        return ''
    try:
        ingles = dict(campo.selection).get(codigo) or ''
    except Exception:
        ingles = ''
    return ETIQUETAS_ES.get(ingles.lower(), ingles or codigo)


def _edad_texto(nacimiento, fin):
    # Años exactos; los menores de un año se muestran en meses o días.
    if not nacimiento or fin < nacimiento:
        return ''
    anios = fin.year - nacimiento.year - (
        (fin.month, fin.day) < (nacimiento.month, nacimiento.day))
    if anios >= 1:
        return '%d año%s' % (anios, '' if anios == 1 else 's')
    meses = ((fin.year - nacimiento.year) * 12 + fin.month - nacimiento.month
        - (1 if fin.day < nacimiento.day else 0))
    if meses >= 1:
        return '%d mes%s' % (meses, '' if meses == 1 else 'es')
    dias = (fin - nacimiento).days
    return '%d día%s' % (dias, '' if dias == 1 else 's')


def _edad_desde_texto(texto):
    # Respaldo para fallecidos sin fecha de óbito: usa la edad que calcula
    # el sistema (por ejemplo "97a. 11m 23d" -> "97 años").
    coincidencia = re.match(r'\s*(\d+)\s*([a-zA-Z])', texto or '')
    if not coincidencia:
        return ''
    numero = int(coincidencia.group(1))
    unidad = coincidencia.group(2).lower()
    if unidad in ('a', 'y'):
        return '%d año%s' % (numero, '' if numero == 1 else 's')
    if unidad == 'm':
        return '%d mes%s' % (numero, '' if numero == 1 else 'es')
    return '%d día%s' % (numero, '' if numero == 1 else 's')


class Patient(metaclass=PoolMeta):
    'Extension del paciente para consolidar Historia Clinica'
    __name__ = 'gnuhealth.patient'

    hc_surgeries = fields.One2Many(
        'gnuhealth.surgery', 'patient', 'Antecedentes Quirurgicos',
        help='Cirugias registradas para este paciente.')
    hc_evaluations = fields.One2Many(
        'gnuhealth.patient.evaluation', 'patient', 'Consultas')
    hc_prescriptions = fields.One2Many(
        'gnuhealth.prescription.order', 'patient', 'Recetas')
    hc_lab_tests = fields.One2Many(
        'gnuhealth.patient.lab.test', 'patient_id', 'Laboratorio')
    hc_imaging = fields.One2Many(
        'gnuhealth.imaging.test.request', 'patient', 'Imagenes')

    # Ultimos valores registrados en las evaluaciones
    hc_weight = fields.Function(
        fields.Float('Peso (kg)', digits=(3, 2)), 'get_hc_vitals')
    hc_height = fields.Function(
        fields.Float('Talla (cm)', digits=(3, 1)), 'get_hc_vitals')
    hc_bmi = fields.Function(
        fields.Float('IMC', digits=(2, 2)), 'get_hc_vitals')

    # Contadores de registros
    hc_vaccination_count = fields.Function(
        fields.Integer('Vacunas'), 'get_hc_counts')
    hc_imaging_count = fields.Function(
        fields.Integer('Imagenes'), 'get_hc_counts')
    hc_lab_count = fields.Function(
        fields.Integer('Laboratorio'), 'get_hc_counts')

    # DNI: se guarda solo con digitos (identificacion alternativa de tipo
    # 'other' con el texto 'DNI') y se muestra con puntos.
    hc_dni = fields.Function(
        fields.Char('DNI'), 'get_hc_dni', searcher='search_hc_dni')

    # Número de historia clínica: identificación alternativa de tipo
    # 'medical_record' (formato PAC + 3 dígitos).
    hc_nhc = fields.Function(
        fields.Char('N.º de historia clínica'), 'get_hc_nhc',
        searcher='search_hc_nhc')

    # Identidad de género y sexo asignado al nacer, como dos datos
    # independientes, y edad en años exactos.
    hc_gender_identity = fields.Function(
        fields.Char('Identidad de género'), 'get_hc_gender')
    hc_sex_birth = fields.Function(
        fields.Char('Sexo al nacer'), 'get_hc_gender')
    hc_age = fields.Function(fields.Char('Edad'), 'get_hc_age')

    # Antropometria como texto: se ve completa en el formulario
    hc_weight_txt = fields.Function(fields.Char('Peso'), 'get_hc_vitals_txt')
    hc_height_txt = fields.Function(fields.Char('Talla'), 'get_hc_vitals_txt')
    hc_bmi_txt = fields.Function(fields.Char('IMC'), 'get_hc_vitals_txt')

    # Problemas relevantes (HCOP) activos del paciente
    hc_problemas = fields.Function(
        fields.One2Many(
            'gnuhealth.patient.disease', None, 'Problemas relevantes'),
        'get_hc_problemas')

    @staticmethod
    def hc_formatear_dni(digitos):
        digitos = ''.join(c for c in (digitos or '') if c.isdigit())
        if not digitos:
            return ''
        return '{:,}'.format(int(digitos)).replace(',', '.')

    @classmethod
    def get_hc_dni(cls, patients, name):
        result = {}
        for patient in patients:
            numero = ''
            for alt in patient.party.alternative_ids:
                if (alt.alternative_id_type == 'other'
                        and alt.other_alternative_id_type == 'DNI'):
                    numero = alt.code
                    break
            result[patient.id] = cls.hc_formatear_dni(numero)
        return result

    @classmethod
    def search_hc_dni(cls, name, clause):
        # Acepta el DNI con o sin puntos (28.172.665 o 28172665).
        AltId = Pool().get('gnuhealth.person_alternative_identification')
        operador = clause[1]
        valor = _solo_digitos(clause[2])
        negativo = operador in ('!=', 'not like', 'not ilike', 'not in')
        base = {'!=': '=', 'not like': 'like', 'not ilike': 'ilike',
                'not in': 'in'}.get(operador, operador)
        encontrados = AltId.search([
            ('alternative_id_type', '=', 'other'),
            ('other_alternative_id_type', '=', 'DNI'),
            ('code', base, valor),
            ])
        personas = [a.party.id for a in encontrados if a.party]
        return [('party', 'not in' if negativo else 'in', personas)]

    @classmethod
    def get_hc_nhc(cls, patients, name):
        result = {}
        for patient in patients:
            codigo = ''
            for alt in patient.party.alternative_ids:
                if alt.alternative_id_type == 'medical_record' and alt.code:
                    codigo = alt.code
                    break
            result[patient.id] = codigo
        return result

    @classmethod
    def search_hc_nhc(cls, name, clause):
        AltId = Pool().get('gnuhealth.person_alternative_identification')
        operador, valor = clause[1], clause[2]
        negativo = operador in ('!=', 'not like', 'not ilike', 'not in')
        base = {'!=': '=', 'not like': 'like', 'not ilike': 'ilike',
                'not in': 'in'}.get(operador, operador)
        encontrados = AltId.search([
            ('alternative_id_type', '=', 'medical_record'),
            ('code', base, valor),
            ])
        personas = [a.party.id for a in encontrados if a.party]
        return [('party', 'not in' if negativo else 'in', personas)]

    @classmethod
    def get_hc_gender(cls, patients, names):
        Party = Pool().get('party.party')
        result = {name: {} for name in names}
        for patient in patients:
            identidad = _etiqueta_es(Party.gender, patient.party.gender)
            sexo = ''
            if 'biological_sex' in cls._fields:
                sexo = _etiqueta_es(
                    cls.biological_sex, patient.biological_sex)
            data = {'hc_gender_identity': identidad, 'hc_sex_birth': sexo}
            for name in names:
                result[name][patient.id] = data[name]
        return result

    @classmethod
    def get_hc_age(cls, patients, name):
        hoy = date.today()
        result = {}
        for patient in patients:
            nacimiento = patient.party.dob
            fin = hoy
            texto = ''
            if patient.deceased:
                defuncion = getattr(patient, 'dod', None)
                if defuncion is None:
                    defuncion = getattr(patient.party, 'dod', None)
                if defuncion:
                    fin = (defuncion.date()
                        if isinstance(defuncion, datetime) else defuncion)
                else:
                    texto = _edad_desde_texto(patient.age)
            if not texto and nacimiento:
                texto = _edad_texto(nacimiento, fin)
            result[patient.id] = texto
        return result

    @classmethod
    def get_hc_vitals(cls, patients, names):
        pool = Pool()
        Evaluation = pool.get('gnuhealth.patient.evaluation')
        result = {name: {} for name in names}
        for patient in patients:
            last = {}
            for key in ('weight', 'height'):
                found = Evaluation.search([
                    ('patient', '=', patient.id),
                    (key, '>', 0),
                    ], order=[('evaluation_start', 'DESC')], limit=1)
                last[key] = getattr(found[0], key) if found else None
            weight, height = last['weight'], last['height']
            bmi = None
            if weight and height:
                bmi = round(weight / ((height / 100.0) ** 2), 2)
            data = {
                'hc_weight': weight,
                'hc_height': height,
                'hc_bmi': bmi,
                }
            for name in names:
                result[name][patient.id] = data[name]
        return result

    @classmethod
    def get_hc_vitals_txt(cls, patients, names):
        base = cls.get_hc_vitals(
            patients, ['hc_weight', 'hc_height', 'hc_bmi'])
        result = {name: {} for name in names}
        for patient in patients:
            peso = base['hc_weight'].get(patient.id)
            talla = base['hc_height'].get(patient.id)
            imc = base['hc_bmi'].get(patient.id)
            data = {
                'hc_weight_txt': (
                    ('%.1f' % peso).replace('.', ',') + ' kg') if peso else '',
                'hc_height_txt': ('%d cm' % round(talla)) if talla else '',
                'hc_bmi_txt': (
                    ('%.1f' % imc).replace('.', ',')) if imc else '',
                }
            for name in names:
                result[name][patient.id] = data[name]
        return result

    @classmethod
    def get_hc_problemas(cls, patients, name):
        Disease = Pool().get('gnuhealth.patient.disease')
        result = {}
        for patient in patients:
            registros = Disease.search([
                ('patient', '=', patient.id),
                ('hcop', '=', True),
                ('is_active', '=', True),
                ], order=[('diagnosed_date', 'ASC')])
            result[patient.id] = [r.id for r in registros]
        return result

    @classmethod
    def get_hc_counts(cls, patients, names):
        # Se cuenta sobre los One2Many del propio paciente en lugar de
        # hacer search_count: asi no dependemos del nombre del campo
        # inverso en cada modelo (en gnuhealth.vaccination es 'name').
        result = {name: {} for name in names}
        for patient in patients:
            data = {
                'hc_vaccination_count': len(patient.vaccinations),
                'hc_imaging_count': len(patient.hc_imaging),
                'hc_lab_count': len(patient.hc_lab_tests),
                }
            for name in names:
                result[name][patient.id] = data[name]
        return result

    @classmethod
    def view_attributes(cls):
        # El banner de alergia solo se ve si el paciente tiene el marcador
        return super(Patient, cls).view_attributes() + [
            ('//group[@id="hc_alerta_alergia"]', 'states', {
                'invisible': ~Eval('crit_allergic'),
            })]


class PatientEvaluation(metaclass=PoolMeta):
    'Columnas resumidas de las consultas para la Historia Clinica'
    __name__ = 'gnuhealth.patient.evaluation'

    hc_fecha_hora = fields.Function(
        fields.Char('Fecha y hora'), 'get_hc_evaluacion')
    hc_esp_prof = fields.Function(
        fields.Char('Especialidad / Profesional'), 'get_hc_evaluacion')
    hc_motivo = fields.Function(
        fields.Char('Motivo de visita'), 'get_hc_evaluacion')
    hc_pa = fields.Function(fields.Char('PA (mmHg)'), 'get_hc_evaluacion')

    @classmethod
    def get_hc_evaluacion(cls, evaluations, names):
        result = {name: {} for name in names}
        for evaluacion in evaluations:
            inicio = evaluacion.evaluation_start
            partes = []
            if evaluacion.specialty:
                partes.append(evaluacion.specialty.rec_name)
            if evaluacion.healthprof:
                partes.append(evaluacion.healthprof.rec_name)
            presion = ''
            if evaluacion.systolic and evaluacion.diastolic:
                presion = '%d/%d' % (
                    evaluacion.systolic, evaluacion.diastolic)
            elif evaluacion.systolic:
                presion = '%d/-' % evaluacion.systolic
            data = {
                'hc_fecha_hora': (
                    inicio.strftime('%d/%m/%Y %H:%M') if inicio else ''),
                'hc_esp_prof': ' / '.join(partes),
                'hc_motivo': (evaluacion.chief_complaint
                    or MOTIVOS_VISITA.get(evaluacion.visit_type, '')),
                'hc_pa': presion,
                }
            for name in names:
                result[name][evaluacion.id] = data[name]
        return result

    @classmethod
    def view_attributes(cls):
        # Resalta la presión arterial solo en la lista de la Historia
        # Clinica (la que contiene la columna hc_pa).
        #   >= 140/90 -> rojo (danger) | >= 130/80 -> amarillo (warning)
        return super(PatientEvaluation, cls).view_attributes() + [
            ('/tree[field[@name="hc_pa"]]', 'visual',
                If((Eval('systolic', 0) >= 140)
                        | (Eval('diastolic', 0) >= 90),
                    'danger',
                    If((Eval('systolic', 0) >= 130)
                            | (Eval('diastolic', 0) >= 80),
                        'warning', ''))),
            ]


class PatientFamilyDiseases(metaclass=PoolMeta):
    'Historia familiar: rama familiar y notas'
    __name__ = 'gnuhealth.patient.family.diseases'

    hc_notes = fields.Char('Estado / Notas')
    hc_rama = fields.Function(fields.Char('Rama familiar'), 'get_hc_rama')

    @classmethod
    def get_hc_rama(cls, records, name):
        try:
            etiquetas = dict(cls.xory.selection)
        except Exception:
            etiquetas = {}
        result = {}
        for registro in records:
            etiqueta = (etiquetas.get(registro.xory) or '').lower()
            if etiqueta.startswith('mat'):
                valor = 'Materna'
            elif etiqueta.startswith('pat'):
                valor = 'Paterna'
            else:
                valor = (etiqueta or registro.xory or '').capitalize()
            result[registro.id] = valor
        return result


class PatientMedication(metaclass=PoolMeta):
    'Estado de la medicacion habitual'
    __name__ = 'gnuhealth.patient.medication'

    hc_estado = fields.Function(fields.Char('Estado'), 'get_hc_estado')

    @classmethod
    def get_hc_estado(cls, records, name):
        result = {}
        for registro in records:
            if registro.discontinued:
                estado = 'Suspendido'
            elif registro.course_completed:
                estado = 'Completo'
            elif registro.is_active:
                estado = 'Activo'
            else:
                estado = 'Inactivo'
            result[registro.id] = estado
        return result


class PrescriptionOrder(metaclass=PoolMeta):
    'Medicamentos recetados en cada orden'
    __name__ = 'gnuhealth.prescription.order'

    hc_medicamentos = fields.Function(
        fields.Char('Medicamento recetado'), 'get_hc_medicamentos')

    @classmethod
    def get_hc_medicamentos(cls, orders, name):
        campo_lineas = None
        for nombre, campo in cls._fields.items():
            if (campo._type == 'one2many'
                    and campo.model_name == 'gnuhealth.prescription.line'):
                campo_lineas = nombre
                break
        result = {}
        for orden in orders:
            lineas = getattr(orden, campo_lineas) if campo_lineas else []
            nombres = [
                linea.medicament.rec_name for linea in lineas
                if linea.medicament]
            result[orden.id] = ', '.join(nombres)
        return result


class Vaccination(metaclass=PoolMeta):
    'Estado de cada dosis para el semaforo de vacunacion'
    __name__ = 'gnuhealth.vaccination'

    hc_estado = fields.Function(fields.Char('Estado'), 'get_hc_estado')

    @classmethod
    def get_hc_estado(cls, records, name):
        # Semaforo segun la fecha de la siguiente dosis:
        #   sin proxima dosis o a mas de 30 dias -> 'Al día'   (verde)
        #   proxima dosis dentro de los 30 dias   -> 'Próxima'  (amarillo)
        #   proxima dosis con fecha vencida       -> 'Atrasada' (rojo)
        hoy = date.today()
        limite = hoy + timedelta(days=30)
        result = {}
        for registro in records:
            proxima = registro.next_dose_date
            if isinstance(proxima, datetime):
                proxima = proxima.date()
            if proxima and proxima < hoy:
                estado = 'Atrasada'
            elif proxima and proxima <= limite:
                estado = 'Próxima'
            else:
                estado = 'Al día'
            result[registro.id] = estado
        return result

    @classmethod
    def view_attributes(cls):
        # El color se aplica solo a la lista de la Historia Clinica
        # (la que contiene la columna hc_estado).
        return super(Vaccination, cls).view_attributes() + [
            ('/tree[field[@name="hc_estado"]]', 'visual',
                If(Eval('hc_estado') == 'Atrasada', 'danger',
                    If(Eval('hc_estado') == 'Próxima', 'warning',
                        'success'))),
            ]


class PatientDisease(metaclass=PoolMeta):
    'Evolucion asociada a cada problema (HCOP)'
    __name__ = 'gnuhealth.patient.disease'

    hc_evoluciones = fields.Function(
        fields.Integer('Evoluciones'), 'get_hc_evolucion')
    hc_ultima = fields.Function(
        fields.Char('Última evolución'), 'get_hc_evolucion')

    @classmethod
    def get_hc_evolucion(cls, records, names):
        result = {name: {} for name in names}
        for registro in records:
            evaluaciones = list(registro.related_evaluations)
            fechas = [e.evaluation_start for e in evaluaciones
                if e.evaluation_start]
            data = {
                'hc_evoluciones': len(evaluaciones),
                'hc_ultima': (
                    max(fechas).strftime('%d/%m/%Y') if fechas else ''),
                }
            for name in names:
                result[name][registro.id] = data[name]
        return result
