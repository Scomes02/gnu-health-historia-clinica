# Carga historias clínicas ficticias en los pacientes de la imagen.
#
# Se hace a través del ORM de Tryton (códigos, secuencias y validaciones
# del sistema). No toca a los pacientes que ya tienen datos: cada bloque
# (condiciones, consultas, recetas, medicación, laboratorio, imágenes y
# vacunas) se crea solo si el paciente todavía no tiene registros de ese tipo.
#
# SIMULACIÓN (por defecto): crea todo dentro de una transacción y al final la
# DESHACE, de modo que no queda nada guardado pero se comprueban todas las
# validaciones. Con --aplicar guarda los cambios.
#
# La transacción se abre con las preferencias del usuario en el contexto
# (empresa, idioma...), igual que el cliente al iniciar sesión. Sin la
# empresa en el contexto, get_institution() devuelve None y módulos como
# health_federation fallan con NoInstitution (SM-FEDERATION-0005).
#
# Antes de cargar se verifica que existan las especialidades, los tipos de
# laboratorio y los estudios de imagen referenciados por ID, y se muestra
# el nombre real de cada uno para poder compararlo entre servidores.
#
# Ejecutar (VM o servidor):
#   /opt/gnuhealth/his-50/venv/bin/python ~/scripts/cargar_historias.py
#   /opt/gnuhealth/his-50/venv/bin/python ~/scripts/cargar_historias.py --pacientes 75,76
#   /opt/gnuhealth/his-50/venv/bin/python ~/scripts/cargar_historias.py --aplicar

import json
import os
import sys
from datetime import date, datetime, timedelta

from trytond.config import config
config.update_etc('/opt/gnuhealth/his-50/etc/trytond.conf')

from trytond.pool import Pool
from trytond.transaction import Transaction

DB = 'health50'
USUARIO = 10   # admin_es, el usuario con el que se abre el cliente
APLICAR = '--aplicar' in sys.argv
SOLO = None
if '--pacientes' in sys.argv:
    SOLO = {int(x) for x in sys.argv[sys.argv.index('--pacientes') + 1].split(',')}

HOY = date.today()

# Pacientes exportados de la VM (los crea crear_pacientes.py en otro
# servidor). Si el archivo existe, los perfiles de esos IDs se buscan por
# IDUP en lugar de por ID, porque en otro servidor los IDs son distintos.
ARCHIVO_PACIENTES = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), 'pacientes_vm.json')


def mapa_idup():
    if not os.path.exists(ARCHIVO_PACIENTES):
        return {}
    with open(ARCHIVO_PACIENTES, encoding='utf-8') as archivo:
        datos = json.load(archivo) or []
    return {d['id']: d['ref'].strip() for d in datos if d.get('ref')}

# --------------------------------------------------------------------------
# Referencias confirmadas en el reconocimiento de la base
# --------------------------------------------------------------------------
ESPECIALIDADES = {'cardio': 6, 'urgencias': 13, 'endocrino': 14, 'familia': 15}
TIPOS_LABORATORIO = {2: 'Hemograma completo', 3: 'Función hepática',
                     5: 'Función renal', 6: 'Hematología',
                     8: 'Análisis de orina', 9: 'Endocrinología'}
ESTUDIOS_IMAGEN = {1: 'Ecografía abdominal', 2: 'Radiografía de tórax'}
VACUNAS = {353: 'BCG', 357: 'Hepatitis B', 359: 'Influenza', 365: 'Neumococo',
           370: 'Tétanos', 445: 'Triple viral (SRP)', 446: 'VPH',
           447: 'Triple bacteriana (DPT)', 372: 'Varicela'}
CODIGOS = {'E11.9', 'E66.9', 'E78.5', 'F32.9', 'I10', 'J06.9', 'J20.9',
           'J45', 'K29.7', 'M54.5', 'N39.0', 'Z00.1'}

POSOLOGIA = {
    'I10': 'Una vez al día, uso continuo',
    'E11.9': 'Con las comidas, uso continuo',
    'E78.5': 'Una vez por la noche, uso continuo',
    'J20.9': 'Cada 8 horas por 7 días',
    'J06.9': 'Cada 8 horas por 5 días',
    'J45': 'Dos inhalaciones cada 6 horas si hay síntomas',
    'N39.0': 'Cada 12 horas por 7 días',
    'K29.7': 'Una vez por la mañana, en ayunas',
    'M54.5': 'Cada 8 horas por 5 días',
    'F32.9': 'Una vez al día, uso continuo',
}


def hace(dias, hora=9, minuto=30):
    d = HOY - timedelta(days=dias)
    return datetime(d.year, d.month, d.day, hora, minuto)


def en(dias):
    d = HOY + timedelta(days=dias)
    return datetime(d.year, d.month, d.day, 9, 0)


# --------------------------------------------------------------------------
# Constructores de datos
# --------------------------------------------------------------------------
def C(codigo, estado, severidad, activo, dias, nota='', hcop=False,
        curado=None, fecha=None):
    return dict(codigo=codigo, estado=estado, severidad=severidad,
                activo=activo, dias=dias, nota=nota, hcop=hcop,
                curado=curado, fecha=fecha)


def E(dias, tipo, visita, motivo, dx, pa=None, fc=None, temp=None,
        peso=None, talla=None, esp='familia', prof=0, urg='a',
        estado='done', alta='home', fecha=None):
    return dict(dias=dias, tipo=tipo, visita=visita, motivo=motivo, dx=dx,
                pa=pa, fc=fc, temp=temp, peso=peso, talla=talla, esp=esp,
                prof=prof, urg=urg, estado=estado, alta=alta, fecha=fecha)


def R(dias, prof, lineas, fecha=None):
    return dict(dias=dias, prof=prof, lineas=lineas, fecha=fecha)


def M(terminos, dx, dias, prof=0):
    return dict(terminos=terminos, dx=dx, dias=dias, prof=prof)


def L(dias, tipo, dx, estado, urgente=False, muestra='Sangre', prof=0):
    return dict(dias=dias, tipo=tipo, dx=dx, estado=estado,
                urgente=urgente, muestra=muestra, prof=prof)


def I(dias, estudio, dx, estado, prof=0, fecha=None):
    return dict(dias=dias, estudio=estudio, dx=dx, estado=estado,
                prof=prof, fecha=fecha)


def V(vacuna, dosis, dias, proxima=None, obs='Sin reacciones adversas', prof=1):
    return dict(vacuna=vacuna, dosis=dosis, dias=dias, proxima=proxima,
                obs=obs, prof=prof)


ENALAPRIL = ('enalapril', 'captopril', 'amlodipine')
METFORMINA = ('metformin',)
ESTATINA = ('simvastatin', 'atorvastatin', 'lovastatin')
ANTIACIDO = ('omeprazole', 'ranitidine')
ANTIINFLAMATORIO = ('ibuprofen', 'diclofenac')
SALBUTAMOL = ('salbutamol',)
CORTICOIDE_INH = ('beclometasone', 'budesonide')
ANTIURINARIO = ('nitrofurantoin', 'ciprofloxacin', 'trimethoprim')
ANTIDEPRESIVO = ('fluoxetine', 'amitriptyline')
ANTIBIOTICO = ('amoxicillin', 'azithromycin', 'erythromycin')
ANALGESICO = ('paracetamol',)

# --------------------------------------------------------------------------
# Perfiles por paciente (id del paciente)
# --------------------------------------------------------------------------
PERFILES = {
    # ---------------- Hospitalizados ----------------
    75: dict(
        conds=[C('I10', 'c', '2_mo', True, 2900, 'En tratamiento crónico', True),
               C('E11.9', 'c', '2_mo', True, 1800, 'Control metabólico regular', True),
               C('E78.5', 'c', '1_mi', True, 1800),
               C('J20.9', 'a', '2_mo', True, 6, 'Motivo de la internación actual')],
        evals=[E(400, 'outpatient', 'followup', 'Control de hipertensión', 'I10', (150, 95), 78, 36.6, 82, 158, 'cardio', 0),
               E(200, 'outpatient', 'followup', 'Control de diabetes', 'E11.9', (138, 88), 74, 36.5, 81, 158, 'endocrino', 1),
               E(6, 'inpatient', 'new', 'Tos y disnea de 4 días', 'J20.9', (142, 90), 96, 38.1, 81, 158, 'urgencias', 2, urg='b'),
               E(3, 'inpatient', 'followup', 'Evolución diaria en sala', 'J20.9', (135, 85), 88, 37.4, 81, 158, 'familia', 0),
               E(1, 'inpatient', 'followup', 'Evolución diaria en sala', 'J20.9', (130, 82), 82, 36.8, 80, 158, 'familia', 0, estado='in_progress')],
        recetas=[R(400, 0, [(ENALAPRIL, 'I10')]), R(200, 1, [(METFORMINA, 'E11.9')]),
                 R(5, 2, [(ANTIBIOTICO, 'J20.9'), (ANALGESICO, 'J20.9')])],
        meds=[M(ENALAPRIL, 'I10', 2900), M(METFORMINA, 'E11.9', 1800)],
        labs=[L(6, 2, 'J20.9', 'tested', True), L(6, 5, 'E11.9', 'tested'), L(2, 3, 'E11.9', 'ordered')],
        imgs=[I(5, 2, 'J20.9', 'done')],
        vacs=[V(359, 1, 200, 165), V(365, 1, 700, -60), V(370, 2, 900, 20)]),
    76: dict(
        conds=[C('I10', 'c', '2_mo', True, 4000, 'En tratamiento crónico', True),
               C('N39.0', 'a', '2_mo', True, 5, 'Motivo de la internación actual'),
               C('M54.5', 'c', '1_mi', True, 900, 'Dolor lumbar crónico'),
               C('F32.9', 'c', '1_mi', True, 700, 'En seguimiento', True)],
        evals=[E(300, 'outpatient', 'followup', 'Control de presión arterial', 'I10', (148, 92), 76, 36.5, 58, 150, 'cardio', 0),
               E(120, 'outpatient', 'followup', 'Dolor lumbar persistente', 'M54.5', (140, 88), 74, 36.4, 57, 150, 'familia', 1),
               E(5, 'inpatient', 'new', 'Fiebre y ardor al orinar', 'N39.0', (125, 78), 102, 38.4, 57, 150, 'urgencias', 2, urg='b'),
               E(2, 'inpatient', 'followup', 'Evolución en sala', 'N39.0', (130, 80), 90, 37.6, 57, 150, 'familia', 0),
               E(0, 'inpatient', 'followup', 'Evolución en sala', 'N39.0', (128, 80), 84, 36.9, 57, 150, 'familia', 0, estado='in_progress')],
        recetas=[R(300, 0, [(ENALAPRIL, 'I10')]), R(120, 1, [(ANTIINFLAMATORIO, 'M54.5')]),
                 R(4, 2, [(ANTIURINARIO, 'N39.0')])],
        meds=[M(ENALAPRIL, 'I10', 4000)],
        labs=[L(5, 8, 'N39.0', 'tested', True, 'Orina'), L(5, 2, 'N39.0', 'tested'), L(1, 5, 'N39.0', 'ordered')],
        imgs=[I(4, 1, 'N39.0', 'done')],
        vacs=[V(359, 1, 150, 215), V(365, 1, 1200, -30), V(370, 3, 2000, 25)]),
    79: dict(
        conds=[C('E11.9', 'c', '2_mo', True, 3500, 'Control metabólico regular', True),
               C('E66.9', 'c', '1_mi', True, 3000, 'Plan de descenso de peso', True),
               C('I10', 'c', '2_mo', True, 3200, 'En tratamiento crónico', True),
               C('K29.7', 'a', '1_mi', True, 8, 'Motivo de la internación actual')],
        evals=[E(250, 'outpatient', 'followup', 'Control de diabetes', 'E11.9', (146, 90), 80, 36.5, 88, 152, 'endocrino', 1),
               E(90, 'outpatient', 'followup', 'Control de peso', 'E66.9', (140, 88), 78, 36.6, 89, 152, 'familia', 0),
               E(8, 'inpatient', 'new', 'Dolor epigástrico y vómitos', 'K29.7', (150, 92), 92, 36.9, 88, 152, 'urgencias', 2, urg='b'),
               E(4, 'inpatient', 'followup', 'Evolución en sala', 'K29.7', (138, 86), 84, 36.7, 88, 152, 'familia', 1),
               E(1, 'inpatient', 'followup', 'Evolución en sala', 'K29.7', (134, 84), 80, 36.6, 87, 152, 'familia', 1, estado='in_progress')],
        recetas=[R(250, 1, [(METFORMINA, 'E11.9')]), R(7, 2, [(ANTIACIDO, 'K29.7')])],
        meds=[M(METFORMINA, 'E11.9', 3500), M(ENALAPRIL, 'I10', 3200)],
        labs=[L(7, 9, 'E11.9', 'tested'), L(7, 2, 'K29.7', 'tested'), L(3, 3, 'K29.7', 'tested')],
        imgs=[I(6, 1, 'K29.7', 'done')],
        vacs=[V(359, 1, 180, 185), V(365, 1, 900, -120), V(357, 3, 400), V(370, 2, 600, 12)]),
    80: dict(
        conds=[C('J45', 'c', '2_mo', True, 2500, 'Asma persistente leve', True),
               C('F32.9', 'c', '1_mi', True, 900, 'En seguimiento', True),
               C('J06.9', 'h', '1_mi', False, 400, 'Resuelto sin complicaciones', False, curado=380)],
        evals=[E(380, 'outpatient', 'new', 'Congestión y dolor de garganta', 'J06.9', (118, 76), 72, 37.2, 64, 163, 'familia', 0),
               E(150, 'outpatient', 'followup', 'Control de asma', 'J45', (120, 78), 70, 36.6, 65, 163, 'familia', 1),
               E(9, 'inpatient', 'new', 'Crisis asmática', 'J45', (125, 80), 104, 36.8, 64, 163, 'urgencias', 2, urg='c'),
               E(5, 'inpatient', 'followup', 'Evolución en sala', 'J45', (120, 78), 92, 36.6, 64, 163, 'familia', 0),
               E(1, 'inpatient', 'followup', 'Evolución en sala', 'J45', (118, 76), 84, 36.6, 64, 163, 'familia', 0, estado='in_progress')],
        recetas=[R(150, 1, [(SALBUTAMOL, 'J45'), (CORTICOIDE_INH, 'J45')]), R(8, 2, [(SALBUTAMOL, 'J45')])],
        meds=[M(SALBUTAMOL, 'J45', 2500), M(ANTIDEPRESIVO, 'F32.9', 900)],
        labs=[L(8, 2, 'J45', 'tested'), L(8, 6, 'J45', 'tested')],
        imgs=[I(8, 2, 'J45', 'done')],
        vacs=[V(359, 1, 140, 225), V(370, 1, 1000, -200), V(446, 2, 500, 60)]),
    81: dict(
        conds=[C('I10', 'c', '3_sv', True, 2200, 'Hipertensión con crisis reciente', True),
               C('E78.5', 'c', '1_mi', True, 2000),
               C('M54.5', 'c', '1_mi', True, 800, 'Dolor lumbar crónico')],
        evals=[E(300, 'outpatient', 'followup', 'Control de presión arterial', 'I10', (152, 96), 80, 36.5, 76, 160, 'cardio', 0),
               E(7, 'inpatient', 'new', 'Cefalea intensa y presión elevada', 'I10', (185, 110), 98, 36.7, 76, 160, 'urgencias', 2, urg='c'),
               E(4, 'inpatient', 'followup', 'Evolución en sala', 'I10', (160, 100), 86, 36.6, 76, 160, 'cardio', 0),
               E(1, 'inpatient', 'followup', 'Evolución en sala', 'I10', (145, 90), 80, 36.5, 76, 160, 'cardio', 0, estado='in_progress')],
        recetas=[R(300, 0, [(ENALAPRIL, 'I10'), (ESTATINA, 'E78.5')]), R(7, 2, [(ENALAPRIL, 'I10')])],
        meds=[M(ENALAPRIL, 'I10', 2200), M(ESTATINA, 'E78.5', 2000)],
        labs=[L(7, 2, 'I10', 'tested'), L(7, 5, 'I10', 'tested'), L(3, 9, 'E78.5', 'ordered')],
        imgs=[I(6, 2, 'I10', 'done')],
        vacs=[V(359, 1, 160, 205), V(370, 3, 1500, 18), V(365, 1, 800, -90)]),
    # ---------------- Fallecido (historia hasta el óbito) ----------------
    13: dict(
        conds=[C('I10', 'c', '2_mo', True, 0, 'Hipertensión de larga evolución', True, fecha=date(2000, 5, 10)),
               C('E11.9', 'c', '2_mo', True, 0, 'Diabetes tipo 2', True, fecha=date(2008, 9, 2)),
               C('J20.9', 'a', '3_sv', True, 0, 'Bronquitis aguda complicada: causa de la última internación', fecha=date(2014, 12, 5))],
        evals=[E(0, 'outpatient', 'followup', 'Control de hipertensión', 'I10', (158, 92), 80, 36.4, 70, 168, 'familia', 0, fecha=datetime(2013, 10, 14, 10, 30)),
               E(0, 'outpatient', 'followup', 'Control de diabetes', 'E11.9', (150, 90), 78, 36.5, 69, 168, 'endocrino', 1, fecha=datetime(2014, 6, 3, 9, 45)),
               E(0, 'inpatient', 'new', 'Disnea y fiebre', 'J20.9', (140, 85), 108, 38.6, 68, 168, 'urgencias', 2, urg='c', fecha=datetime(2014, 12, 5, 21, 10)),
               E(0, 'inpatient', 'followup', 'Evolución en sala', 'J20.9', (135, 80), 100, 38.0, 68, 168, 'familia', 0, fecha=datetime(2014, 12, 12, 9, 0)),
               E(0, 'inpatient', 'followup', 'Deterioro respiratorio', 'J20.9', (95, 55), 124, 36.2, 67, 168, 'urgencias', 2, urg='c', alta='death', fecha=datetime(2014, 12, 18, 10, 15))],
        recetas=[R(0, 0, [(ENALAPRIL, 'I10')], fecha=datetime(2013, 10, 14, 10, 45)),
                 R(0, 1, [(METFORMINA, 'E11.9')], fecha=datetime(2014, 6, 3, 10, 0)),
                 R(0, 2, [(ANTIBIOTICO, 'J20.9')], fecha=datetime(2014, 12, 5, 22, 0))],
        imgs=[I(0, 2, 'J20.9', 'done', fecha=datetime(2014, 12, 6, 8, 30))]),
    # ---------------- Paciente con historia previa: solo vacunas ----------------
    1: dict(vacs=[V(370, 3, 1800, -30), V(357, 3, 2500), V(359, 1, 330, 35), V(365, 1, 200, 10)]),
    # ---------------- Ambulatorios ----------------
    6: dict(
        conds=[C('J06.9', 'h', '1_mi', False, 60, 'Resuelto sin complicaciones', False, curado=50)],
        evals=[E(60, 'outpatient', 'new', 'Resfrío con tos y fiebre', 'J06.9', (100, 65), 95, 37.9, 34, 140, 'familia', 0),
               E(200, 'outpatient', 'well_child', 'Control pediátrico anual', 'Z00.1', (98, 62), 86, 36.6, 32, 138, 'familia', 1)],
        vacs=[V(447, 1, 300), V(445, 2, 1500), V(372, 1, 1400, -40)]),
    12: dict(
        conds=[C('M54.5', 'a', '1_mi', True, 20, 'Lumbalgia mecánica')],
        evals=[E(20, 'outpatient', 'new', 'Dolor lumbar', 'M54.5', (122, 80), 70, 36.5, 78, 175, 'familia', 2)],
        recetas=[R(20, 2, [(ANTIINFLAMATORIO, 'M54.5')])]),
    17: dict(
        evals=[E(150, 'outpatient', 'well_child', 'Control pediátrico', 'Z00.1', (90, 55), 100, 36.7, 14, 95, 'familia', 1)],
        vacs=[V(353, 1, 1000), V(357, 3, 900), V(445, 1, 700, 700), V(447, 3, 400, -20)]),
    21: dict(
        conds=[C('I10', 'c', '2_mo', True, 3000, 'En tratamiento crónico', True),
               C('E78.5', 'c', '1_mi', True, 2500)],
        evals=[E(180, 'outpatient', 'followup', 'Control de presión arterial', 'I10', (150, 92), 76, 36.4, 74, 168, 'cardio', 0),
               E(30, 'outpatient', 'followup', 'Control de presión arterial', 'I10', (142, 88), 74, 36.5, 74, 168, 'cardio', 0)],
        recetas=[R(30, 0, [(ENALAPRIL, 'I10')])],
        meds=[M(ENALAPRIL, 'I10', 3000)]),
    22: dict(
        conds=[C('J06.9', 'h', '1_mi', False, 45, 'Resuelto', False, curado=38)],
        evals=[E(45, 'outpatient', 'new', 'Dolor de garganta', 'J06.9', (120, 76), 68, 37.5, 76, 178, 'familia', 2)]),
    61: dict(
        conds=[C('K29.7', 'c', '1_mi', True, 300, 'En seguimiento')],
        evals=[E(100, 'outpatient', 'new', 'Acidez y dolor epigástrico', 'K29.7', (126, 82), 72, 36.6, 85, 172, 'familia', 1)],
        recetas=[R(100, 1, [(ANTIACIDO, 'K29.7')])]),
    70: dict(
        conds=[C('J20.9', 'h', '1_mi', False, 120, 'Resuelto', False, curado=105)],
        evals=[E(120, 'outpatient', 'new', 'Tos con silbidos', 'J20.9', (95, 60), 110, 37.8, 26, 125, 'familia', 1),
               E(10, 'outpatient', 'well_child', 'Control pediátrico', 'Z00.1', (95, 60), 88, 36.6, 27, 126, 'familia', 1)],
        vacs=[V(445, 2, 1200), V(447, 4, 300, 25)]),
    71: dict(
        conds=[C('I10', 'c', '2_mo', True, 3500, 'En tratamiento crónico', True),
               C('E11.9', 'c', '2_mo', True, 3000, 'Control metabólico regular', True)],
        evals=[E(200, 'outpatient', 'followup', 'Control de presión arterial', 'I10', (146, 90), 78, 36.5, 80, 170, 'cardio', 0),
               E(60, 'outpatient', 'followup', 'Control de glucemia', 'E11.9', (140, 86), 76, 36.5, 81, 170, 'endocrino', 1)],
        recetas=[R(60, 1, [(METFORMINA, 'E11.9')])],
        meds=[M(METFORMINA, 'E11.9', 3000)]),
    72: dict(
        conds=[C('M54.5', 'a', '1_mi', True, 15, 'Lumbalgia mecánica')],
        evals=[E(15, 'outpatient', 'new', 'Dolor lumbar', 'M54.5', (124, 80), 72, 36.6, 86, 177, 'familia', 2)]),
    73: dict(
        conds=[C('N39.0', 'h', '1_mi', False, 90, 'Resuelto', False, curado=80)],
        evals=[E(90, 'outpatient', 'new', 'Ardor al orinar', 'N39.0', (112, 70), 74, 36.8, 60, 162, 'familia', 0)],
        recetas=[R(90, 0, [(ANTIURINARIO, 'N39.0')])]),
    74: dict(
        conds=[C('E66.9', 'c', '1_mi', True, 1500, 'Plan de descenso de peso', True),
               C('E78.5', 'c', '1_mi', True, 1500)],
        evals=[E(120, 'outpatient', 'followup', 'Control de peso', 'E66.9', (134, 86), 76, 36.5, 92, 160, 'familia', 1)]),
    77: dict(
        conds=[C('I10', 'c', '2_mo', True, 1800, 'En tratamiento crónico', True),
               C('E78.5', 'c', '1_mi', True, 1800)],
        evals=[E(80, 'outpatient', 'followup', 'Control de presión arterial', 'I10', (152, 94), 80, 36.6, 90, 172, 'cardio', 0)],
        recetas=[R(80, 0, [(ENALAPRIL, 'I10')])]),
    78: dict(
        conds=[C('J06.9', 'h', '1_mi', False, 70, 'Resuelto', False, curado=62)],
        evals=[E(70, 'outpatient', 'new', 'Resfrío', 'J06.9', (110, 70), 74, 37.4, 56, 163, 'familia', 2)]),
    82: dict(
        conds=[C('K29.7', 'a', '1_mi', True, 25, 'En estudio')],
        evals=[E(25, 'outpatient', 'new', 'Dolor abdominal alto', 'K29.7', (128, 84), 74, 36.7, 88, 176, 'familia', 1)],
        recetas=[R(25, 1, [(ANTIACIDO, 'K29.7')])]),
}


def validar_perfiles():
    errores = []
    for pid, perfil in PERFILES.items():
        codigos = set()
        for c in perfil.get('conds', []):
            codigos.add(c['codigo'])
        for clave in ('evals', 'labs', 'imgs', 'meds'):
            for x in perfil.get(clave, []):
                codigos.add(x['dx'])
        for r in perfil.get('recetas', []):
            for _, dx in r['lineas']:
                codigos.add(dx)
        for codigo in codigos - CODIGOS:
            errores.append('paciente %d: código %s fuera de la lista' % (pid, codigo))
        for e in perfil.get('evals', []):
            if e['esp'] not in ESPECIALIDADES:
                errores.append('paciente %d: especialidad %s' % (pid, e['esp']))
        for x in perfil.get('labs', []):
            if x['tipo'] not in TIPOS_LABORATORIO:
                errores.append('paciente %d: laboratorio %s' % (pid, x['tipo']))
        for x in perfil.get('imgs', []):
            if x['estudio'] not in ESTUDIOS_IMAGEN:
                errores.append('paciente %d: imagen %s' % (pid, x['estudio']))
        for x in perfil.get('vacs', []):
            if x['vacuna'] not in VACUNAS:
                errores.append('paciente %d: vacuna %s' % (pid, x['vacuna']))
    return errores


def fecha_de(especificacion):
    return especificacion.get('fecha') or hace(especificacion['dias'])


def verificar_catalogos(pool):
    # Los IDs de catálogo vienen del reconocimiento de la base de la VM.
    # En otro servidor pueden faltar o corresponder a otro registro:
    # si falta alguno se aborta (y la transacción se deshace); si existe,
    # se imprime su nombre real para comparar con el esperado.
    revisiones = [
        ('gnuhealth.specialty', 'Especialidades',
            {v: k for k, v in ESPECIALIDADES.items()}),
        ('gnuhealth.lab.test_type', 'Tipos de laboratorio', TIPOS_LABORATORIO),
        ('gnuhealth.imaging.test', 'Estudios de imagen', ESTUDIOS_IMAGEN),
    ]
    faltantes = []
    print('Catálogos referenciados (id: esperado -> nombre en esta base)')
    for modelo, titulo, esperados in revisiones:
        Model = pool.get(modelo)
        existentes = {r.id: r for r in Model.search(
            [('id', 'in', sorted(esperados))])}
        print('  %s' % titulo)
        for rid in sorted(esperados):
            registro = existentes.get(rid)
            if registro is None:
                faltantes.append('%s id %d (%s)' % (modelo, rid, esperados[rid]))
                print('    %4d: %-24s -> NO EXISTE' % (rid, esperados[rid]))
            else:
                print('    %4d: %-24s -> %s' % (
                    rid, esperados[rid], registro.rec_name))
    print()
    if faltantes:
        raise RuntimeError(
            'faltan registros de catálogo: %s' % '; '.join(faltantes))


def cargar(pool):
    Patient = pool.get('gnuhealth.patient')
    Prof = pool.get('gnuhealth.healthprofessional')
    Pathology = pool.get('gnuhealth.pathology')
    Medicament = pool.get('gnuhealth.medicament')
    Disease = pool.get('gnuhealth.patient.disease')
    Evaluation = pool.get('gnuhealth.patient.evaluation')
    Order = pool.get('gnuhealth.prescription.order')
    Medication = pool.get('gnuhealth.patient.medication')
    LabTest = pool.get('gnuhealth.patient.lab.test')
    Imaging = pool.get('gnuhealth.imaging.test.request')
    Vaccination = pool.get('gnuhealth.vaccination')

    profesionales = Prof.search([], order=[('id', 'ASC')])
    if not profesionales:
        raise SystemExit('No hay profesionales de la salud cargados.')

    def prof(indice):
        return profesionales[indice % len(profesionales)]

    patologia = {p.code: p for p in Pathology.search([('code', 'in', sorted(CODIGOS))])}
    faltan = CODIGOS - set(patologia)
    if faltan:
        print('AVISO: códigos CIE-10 que no están en el catálogo: %s' % sorted(faltan))

    cache_med = {}

    def medicamento(terminos):
        if terminos in cache_med:
            return cache_med[terminos]
        encontrado = None
        for termino in terminos:
            resultado = Medicament.search(
                [('product', 'ilike', '%' + termino + '%')], limit=1)
            if resultado:
                encontrado = resultado[0]
                break
        cache_med[terminos] = encontrado
        if encontrado is None:
            print('AVISO: no se encontró ningún medicamento para %s' % (terminos,))
        return encontrado

    vacunas_ok = {m.id for m in Medicament.search([('id', 'in', sorted(VACUNAS))])}
    for faltante in sorted(set(VACUNAS) - vacunas_ok):
        print('AVISO: la vacuna %d no existe en el catálogo' % faltante)

    pedido_lab = max([t.request or 0 for t in LabTest.search([])] or [0])
    totales = dict(condiciones=0, consultas=0, recetas=0, medicacion=0,
                   laboratorio=0, imagenes=0, vacunas=0)

    # perfil_id = ID del perfil (el de la VM). Los que están en pacientes_vm.json
    # se buscan por IDUP; el resto (pacientes de la imagen) por ID.
    idups = mapa_idup()
    por_id = [k for k in PERFILES if k not in idups]
    pacientes = {p.id: p for p in Patient.search([('id', 'in', sorted(por_id))])}
    for perfil_id, ref in idups.items():
        if perfil_id in PERFILES:
            encontrado = Patient.search([('party.ref', '=', ref)], limit=1)
            if encontrado:
                pacientes[perfil_id] = encontrado[0]

    for perfil_id in sorted(PERFILES):
        if SOLO and perfil_id not in SOLO:
            continue
        paciente = pacientes.get(perfil_id)
        if paciente is None:
            if perfil_id in idups:
                print('paciente %d (IDUP %s): no existe, se omite'
                      % (perfil_id, idups[perfil_id]))
            else:
                print('paciente %d: no existe, se omite' % perfil_id)
            continue
        perfil = PERFILES[perfil_id]
        # pid = ID real en ESTA base (puede diferir del de la VM)
        pid = paciente.id

        # La "Página de la vida" (Page of Life) se genera sola al guardar
        # condiciones, consultas y otros registros, y exige la cuenta de
        # federación de la persona: si falta, se completa con su IDUP.
        party = paciente.party
        Party = pool.get('party.party')
        if ('federation_account' in Party._fields
                and not party.federation_account and party.ref):
            Party.write([party], {'federation_account': party.ref})
            print('    paciente %d: cuenta de federación = IDUP (%s)' % (
                pid, party.ref))

        hechos = dict(condiciones=0, consultas=0, recetas=0, medicacion=0,
                      laboratorio=0, imagenes=0, vacunas=0)

        # Condiciones
        if perfil.get('conds') and not Disease.search_count([('patient', '=', pid)]):
            for c in perfil['conds']:
                if c['codigo'] not in patologia:
                    continue
                desde = c['fecha'] or (HOY - timedelta(days=c['dias']))
                valores = {
                    'patient': pid,
                    'pathology': patologia[c['codigo']].id,
                    'status': c['estado'],
                    'is_active': c['activo'],
                    'diagnosed_date': desde,
                    'short_comment': c['nota'] or None,
                    'hcop': c['hcop'],
                    'healthprof': prof(0).id,
                }
                if c['severidad']:
                    valores['disease_severity'] = c['severidad']
                if c['curado']:
                    valores['healed_date'] = (
                        HOY - timedelta(days=c['curado'])
                        if isinstance(c['curado'], int) else c['curado'])
                Disease.create([valores])
                hechos['condiciones'] += 1

        def condicion(codigo):
            if codigo not in patologia:
                return None
            encontrada = Disease.search([
                ('patient', '=', pid),
                ('pathology', '=', patologia[codigo].id)], limit=1)
            return encontrada[0] if encontrada else None

        # Consultas
        if perfil.get('evals') and not Evaluation.search_count([('patient', '=', pid)]):
            for e in perfil['evals']:
                inicio = fecha_de(e)
                valores = {
                    'patient': pid,
                    'healthprof': prof(e['prof']).id,
                    'specialty': ESPECIALIDADES[e['esp']],
                    'evaluation_type': e['tipo'],
                    'visit_type': e['visita'],
                    'urgency': e['urg'],
                    'chief_complaint': e['motivo'],
                    'evaluation_start': inicio,
                    'state': e['estado'],
                    'discharge_reason': e['alta'],
                }
                if e['estado'] == 'done':
                    valores['evaluation_endtime'] = inicio + timedelta(minutes=25)
                if e['dx'] in patologia:
                    valores['diagnosis'] = patologia[e['dx']].id
                    enlace = condicion(e['dx'])
                    if enlace:
                        valores['related_condition'] = enlace.id
                if e['pa']:
                    valores['systolic'], valores['diastolic'] = e['pa']
                if e['fc']:
                    valores['bpm'] = e['fc']
                if e['temp']:
                    valores['temperature'] = e['temp']
                if e['peso'] and e['talla']:
                    valores['weight'] = float(e['peso'])
                    valores['height'] = float(e['talla'])
                    valores['bmi'] = round(e['peso'] / ((e['talla'] / 100.0) ** 2), 2)
                Evaluation.create([valores])
                hechos['consultas'] += 1

        # Recetas
        if perfil.get('recetas') and not Order.search_count([('patient', '=', pid)]):
            for r in perfil['recetas']:
                lineas = []
                for terminos, dx in r['lineas']:
                    med = medicamento(terminos)
                    if med is None:
                        continue
                    linea = {'medicament': med.id, 'quantity': 1,
                             'short_comment': POSOLOGIA.get(dx)}
                    if dx in patologia:
                        linea['indication'] = patologia[dx].id
                    lineas.append(linea)
                if not lineas:
                    continue
                # prescription_warning_ack = casilla "Verificado" del
                # formulario: validate() la exige (PrescriptionSafetyCheck,
                # SM-CORE-0018). Las advertencias de embarazo/alergia no se
                # marcan, así que con el acuse alcanza para pasar el control.
                Order.create([{
                    'patient': pid,
                    'healthprof': prof(r['prof']).id,
                    'prescription_date': fecha_de(r),
                    'prescription_warning_ack': True,
                    'state': 'done',
                    'prescription_line': [('create', lineas)],
                }])
                hechos['recetas'] += 1

        # Medicación habitual
        if perfil.get('meds') and not Medication.search_count([('patient', '=', pid)]):
            for m in perfil['meds']:
                med = medicamento(m['terminos'])
                if med is None:
                    continue
                valores = {
                    'patient': pid,
                    'medicament': med.id,
                    'start_treatment': hace(m['dias']),
                    'is_active': True,
                    'healthprof': prof(m['prof']).id,
                }
                if m['dx'] in patologia:
                    valores['indication'] = patologia[m['dx']].id
                Medication.create([valores])
                hechos['medicacion'] += 1

        # Laboratorio
        if perfil.get('labs') and not LabTest.search_count([('patient_id', '=', pid)]):
            ultimo_dia = None
            for x in perfil['labs']:
                if ultimo_dia != x['dias']:
                    pedido_lab += 1
                    ultimo_dia = x['dias']
                valores = {
                    'test_type': x['tipo'],
                    'patient_id': pid,
                    'source_type': 'patient',
                    'date': hace(x['dias'], 8, 15),
                    'doctor_id': prof(x['prof']).id,
                    'state': x['estado'],
                    'urgent': x['urgente'],
                    'request': pedido_lab,
                    'specimen_type': x['muestra'],
                }
                if x['dx'] in patologia:
                    valores['context'] = patologia[x['dx']].id
                LabTest.create([valores])
                hechos['laboratorio'] += 1

        # Imágenes
        if perfil.get('imgs') and not Imaging.search_count([('patient', '=', pid)]):
            for x in perfil['imgs']:
                valores = {
                    'patient': pid,
                    'date': x['fecha'] or hace(x['dias'], 11, 0),
                    'doctor': prof(x['prof']).id,
                    'requested_test': x['estudio'],
                    'state': 'done' if x['estado'] == 'done' else 'requested',
                }
                if x['dx'] in patologia:
                    valores['context'] = patologia[x['dx']].id
                Imaging.create([valores])
                hechos['imagenes'] += 1

        # Vacunas
        if perfil.get('vacs') and not Vaccination.search_count([('patient', '=', pid)]):
            for x in perfil['vacs']:
                if x['vacuna'] not in vacunas_ok:
                    continue
                valores = {
                    'patient': pid,
                    'vaccine': x['vacuna'],
                    'dose': x['dosis'],
                    'date': hace(x['dias'], 10, 0),
                    'observations': x['obs'],
                    'healthprof': prof(x['prof']).id,
                    'state': 'done',
                }
                if x['proxima'] is not None:
                    valores['next_dose_date'] = en(x['proxima'])
                Vaccination.create([valores])
                hechos['vacunas'] += 1

        for clave, cantidad in hechos.items():
            totales[clave] += cantidad
        print('%3d %-26s cond %2d | consultas %2d | recetas %2d | medicación %2d '
              '| laboratorio %2d | imágenes %2d | vacunas %2d' % (
                  perfil_id, (paciente.party.rec_name or '')[:26],
                  hechos['condiciones'], hechos['consultas'], hechos['recetas'],
                  hechos['medicacion'], hechos['laboratorio'],
                  hechos['imagenes'], hechos['vacunas']))
    return totales


def main():
    errores = validar_perfiles()
    if errores:
        print('Errores en los datos del script:')
        for linea in errores:
            print('  ' + linea)
        raise SystemExit(1)

    Pool.start()
    pool = Pool(DB)
    pool.init()
    print()
    print('MODO: %s' % ('APLICAR CAMBIOS' if APLICAR else
                        'SIMULACIÓN (se crea todo y al final se deshace)'))
    print()
    with Transaction().start(DB, USUARIO) as transaction:
        # Cargar en el contexto las preferencias del usuario (empresa,
        # idioma, etc.), igual que hace el cliente al iniciar sesión.
        User = pool.get('res.user')
        contexto = User.get_preferences(context_only=True)
        if not contexto.get('company'):
            print('ERROR: el usuario %d no tiene empresa asignada.' % USUARIO)
            print('No se guardó nada.')
            transaction.rollback()
            raise SystemExit(1)
        try:
            with transaction.set_context(contexto):
                verificar_catalogos(pool)
                totales = cargar(pool)
        except Exception as error:
            transaction.rollback()
            print()
            print('ERROR: %s: %s' % (type(error).__name__, error))
            print('No se guardó nada.')
            raise SystemExit(1)
        print('-' * 100)
        for clave, cantidad in totales.items():
            print('  %-14s %d' % (clave, cantidad))
        print()
        if APLICAR:
            transaction.commit()
            print('Cambios guardados.')
        else:
            transaction.rollback()
            print('SIMULACIÓN terminada sin errores: no se guardó nada.')
            print('Para guardar los cambios, ejecutar con --aplicar.')


if __name__ == '__main__':
    main()
