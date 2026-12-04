# Completa los datos clínicos y personales de los 14 pacientes extra
# (los exportados de la VM en pacientes_vm.json).
#
# Para cada paciente, a partir de su EDAD, SEXO y las CONDICIONES que ya
# tiene cargadas (cargar_historias.py), completa SOLO lo que está vacío:
#
#   1. "Centrarse en" (crit_*): HBP, DBT, mental, nutrición, alérgico...
#      según sus diagnósticos.
#   2. Alergias: condiciones marcadas como alergia (is_allergy), en una
#      proporción realista (4 de 14). Las severas tildan "Alérgico" y
#      muestran el banner rojo. Nunca se asigna una alergia a un fármaco
#      que el paciente ya tiene recetado.
#   3. Antecedentes familiares coherentes con sus patologías (HTA, DBT,
#      dislipemia, asma, depresión, obesidad) + antecedentes frecuentes en
#      la población (IAM, ACV, cáncer de mama/colon/próstata).
#   4. Datos personales: grupo sanguíneo y Rh (distribución argentina),
#      estado civil, nivel educativo y ocupación según la edad.
#   5. Hábitos (estilo de vida): tabaco, alcohol, actividad física, sueño,
#      comidas, sal, café, dieta; coherentes con edad y enfermedades.
#   6. "Información crítica" (texto libre) con el resumen para el médico.
#
# Los valores "al azar" salen de una semilla fija por IDUP: cada corrida
# genera exactamente los mismos datos.
#
# SIMULACIÓN (por defecto): hace todo y al final lo DESHACE.
# Con --aplicar guarda los cambios.
#
# Ejecutar en el servidor:
#   /opt/gnuhealth/his-50/venv/bin/python ~/scripts/completar_hc_extras.py
#   /opt/gnuhealth/his-50/venv/bin/python ~/scripts/completar_hc_extras.py --aplicar

import json
import os
import random
import sys
import zlib
from datetime import date, timedelta

from trytond.config import config
config.update_etc('/opt/gnuhealth/his-50/etc/trytond.conf')

from trytond.pool import Pool
from trytond.transaction import Transaction

DB = 'health50'
USUARIO = 10   # admin_es
APLICAR = '--aplicar' in sys.argv
ARCHIVO = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), 'pacientes_vm.json')
HOY = date.today()

# ---------------------------------------------------------------------------
# 1. Diagnóstico -> marcador "Centrarse en"
# ---------------------------------------------------------------------------
MARCADORES = {
    'I10': 'crit_hbp',          # Hipertensión
    'E11.9': 'crit_dbt',        # Diabetes tipo 2
    'F32.9': 'crit_mental',     # Depresión
    'E66.9': 'crit_nutrition',  # Obesidad
}

# ---------------------------------------------------------------------------
# 2. Alergias (clave = ID del paciente en la VM, como en cargar_historias.py)
#    conflicto = términos de medicamentos que el paciente NO puede tener
#    recetados para que la alergia sea coherente.
# ---------------------------------------------------------------------------
ALERGIAS = {
    70: dict(codigo='T78.1', tipo='fa', severidad='3_sv', severa=True,
             nota='Alergia al maní: urticaria y angioedema. '
                  'Indicado autoinyector de adrenalina.',
             critica='ALERGIA ALIMENTARIA SEVERA AL MANÍ (urticaria y '
                     'angioedema). Lleva autoinyector de adrenalina.',
             conflicto=()),
    73: dict(codigo='Z88.0', tipo='da', severidad='3_sv', severa=True,
             nota='Alergia a penicilinas: anafilaxia tras amoxicilina.',
             critica='ALERGIA SEVERA A PENICILINAS (anafilaxia). '
                     'No indicar betalactámicos.',
             conflicto=('penicillin', 'amoxicillin', 'ampicillin',
                        'cefalexin', 'ceftriaxone')),
    77: dict(codigo='Z88.6', tipo='da', severidad='3_sv', severa=True,
             nota='Alergia a AINEs: broncoespasmo y edema facial con '
                  'ibuprofeno.',
             critica='ALERGIA SEVERA A AINEs (ibuprofeno, diclofenac, '
                     'aspirina). Usar paracetamol.',
             conflicto=('ibuprofen', 'diclofenac', 'aspirin',
                        'acetylsalicylic', 'naproxen', 'ketorolac')),
    80: dict(codigo='J30.4', tipo='ma', severidad='1_mi', severa=False,
             nota='Rinitis alérgica (ácaros del polvo), asociada a su asma.',
             critica=None,
             conflicto=()),
}

# ---------------------------------------------------------------------------
# 3. Antecedentes familiares
#    (pariente, rama, código). Rama: 'm' materna, 'f' paterna, 's' hermano/a
# ---------------------------------------------------------------------------
FAMILIA_POR_DIAGNOSTICO = {
    'I10': [('father', 'f', 'I10'), ('grandmother', 'm', 'I10')],
    'E11.9': [('mother', 'm', 'E11.9')],
    'E78.5': [('father', 'f', 'E78.5')],
    'E66.9': [('mother', 'm', 'E66.9')],
    'J45': [('mother', 'm', 'J45')],
    'F32.9': [('mother', 'm', 'F32.9')],
}
# Antecedentes frecuentes en la población; se eligen 2 por paciente.
FAMILIA_POBLACION = [
    ('grandfather', 'f', 'I21.9', None),   # IAM abuelo paterno
    ('grandfather', 'm', 'I64', None),     # ACV abuelo materno
    ('grandmother', 'f', 'E11.9', None),   # DBT abuela paterna
    ('grandmother', 'm', 'I10', None),     # HTA abuela materna
    ('uncle', 'f', 'C18.9', None),         # Cáncer de colon tío paterno
    ('aunt', 'm', 'C50.9', 'f'),           # Cáncer de mama (pacientes mujeres)
    ('grandfather', 'f', 'C61', 'm'),      # Cáncer de próstata (pacientes varones)
]

# ---------------------------------------------------------------------------
# 4. Datos personales
# ---------------------------------------------------------------------------
# Grupo sanguíneo en Argentina (aprox.): O+ 50 %, A+ 31 %, B+ 9 %, AB+ 2,5 %,
# O- 4,5 %, A- 2,5 %, B- 0,5 %
GRUPOS = [(('O', '+'), 500), (('A', '+'), 310), (('B', '+'), 90),
          (('AB', '+'), 25), (('O', '-'), 45), (('A', '-'), 25),
          (('B', '-'), 5)]
# Ocupaciones del catálogo de GNU Health (por código)
OCUPACIONES_ADULTOS = {
    'f': ['584', '399', '520', '29', '503', '267', '251', '57', '517'],
    'm': ['145', '15', '159', '353', '503', '584', '57', '187', '69'],
}
OCUPACION_ESTUDIANTE = '562'


def edad(dob):
    if not dob:
        return 40
    return HOY.year - dob.year - ((HOY.month, HOY.day) < (dob.month, dob.day))


def elegir_ponderado(rnd, opciones):
    total = sum(p for _, p in opciones)
    x = rnd.uniform(0, total)
    for valor, peso in opciones:
        x -= peso
        if x <= 0:
            return valor
    return opciones[-1][0]


def estado_civil(rnd, anios):
    if anios < 18:
        return 's'
    if anios < 30:
        return elegir_ponderado(rnd, [('s', 65), ('c', 30), ('m', 5)])
    if anios < 60:
        return elegir_ponderado(rnd, [('m', 45), ('c', 20), ('d', 15),
                                      ('s', 15), ('x', 5)])
    return elegir_ponderado(rnd, [('m', 50), ('w', 30), ('d', 10), ('s', 10)])


def educacion(rnd, anios):
    if anios < 6:
        return '0'
    if anios < 13:
        return '1'     # cursando la primaria
    if anios < 18:
        return '3'     # cursando la secundaria
    if anios >= 65:
        return elegir_ponderado(rnd, [('2', 35), ('3', 20), ('4', 30),
                                      ('5', 15)])
    return elegir_ponderado(rnd, [('2', 10), ('3', 15), ('4', 45), ('5', 30)])


def habitos(rnd, anios, codigos):
    """Devuelve (valores de estilo de vida, descripción corta)."""
    v = {}
    if anios < 18:
        v.update(sleep_hours=10 if anios < 12 else 9, number_of_meals=4,
                 exercise=True, exercise_minutes_day=60,
                 smoking=False, alcohol=False, coffee=False,
                 soft_drinks=rnd.random() < 0.5, salt=False)
        return v, 'Menor: actividad física escolar, sin tabaco ni alcohol'

    hta = 'I10' in codigos
    dbt = 'E11.9' in codigos
    obeso = 'E66.9' in codigos
    asma = 'J45' in codigos
    gastritis = 'K29.7' in codigos

    # Tabaco (prevalencia adulta en Argentina ~22 %)
    fuma = rnd.random() < 0.22 and not asma
    ex_fumador = ((not fuma) and anios >= 25
                  and (rnd.random() < (0.35 if anios >= 50 else 0.15)
                       or (asma and rnd.random() < 0.5)))
    v['smoking'] = fuma
    v['ex_smoker'] = ex_fumador
    if fuma:
        v['smoking_number'] = rnd.choice([5, 8, 10, 15, 20])
        v['age_start_smoking'] = rnd.randint(14, min(19, anios - 1))
    elif ex_fumador:
        inicio = rnd.randint(15, 20)
        v['age_start_smoking'] = inicio
        v['age_quit_smoking'] = min(anios - 1, inicio + rnd.randint(4, 25))

    # Alcohol: consumo social leve; nada si hay gastritis o depresión tratada
    toma = (rnd.random() < 0.5 and not gastritis
            and 'F32.9' not in codigos)
    v['alcohol'] = toma
    if toma:
        v['age_start_drinking'] = rnd.randint(16, min(20, anios))
        v['alcohol_wine_number'] = rnd.choice([0, 1, 1])
        v['alcohol_beer_number'] = rnd.choice([0, 0, 1])

    # Actividad física (~45 % de adultos activos; menos con obesidad)
    activo = rnd.random() < (0.25 if obeso else 0.45)
    v['exercise'] = activo
    if activo:
        v['exercise_minutes_day'] = rnd.choice([30, 30, 45, 60])

    v['sleep_hours'] = rnd.choice([6, 7, 7, 8]) if anios < 65 else rnd.choice([6, 7, 8])
    v['number_of_meals'] = 4 if (dbt or anios >= 65) else rnd.choice([3, 4])
    v['coffee'] = rnd.random() < 0.6 and not gastritis
    if v['coffee']:
        v['coffee_cups'] = rnd.choice([1, 2, 2, 3])
    v['soft_drinks'] = rnd.random() < 0.4 and not dbt
    v['salt'] = not hta and rnd.random() < 0.4

    dietas = []
    if hta:
        dietas.append('hiposódica')
    if dbt:
        dietas.append('para diabéticos (sin azúcares simples)')
    if obeso:
        dietas.append('hipocalórica')
    if 'E78.5' in codigos:
        dietas.append('baja en grasas saturadas')
    if gastritis:
        dietas.append('de protección gástrica')
    v['diet'] = bool(dietas)
    if dietas:
        v['diet_info'] = ('Dieta ' + ', '.join(dietas))[:100]

    partes = []
    partes.append('fuma %d cig/día' % v['smoking_number'] if fuma
                  else ('ex fumador/a' if ex_fumador else 'no fuma'))
    partes.append('alcohol social' if toma else 'no toma alcohol')
    partes.append('actividad física %d min/día' % v['exercise_minutes_day']
                  if activo else 'sedentario/a')
    return v, ', '.join(partes)


def texto_critico(anios, codigos, alergia):
    partes = []
    if alergia and alergia['severa']:
        partes.append(alergia['critica'])
    if 'I10' in codigos and 'E11.9' in codigos:
        partes.append('Paciente hipertenso/a y diabético/a: alto riesgo '
                      'cardiovascular. Controlar presión y glucemia en '
                      'cada consulta.')
    elif 'I10' in codigos:
        partes.append('HTA crónica en tratamiento: controlar presión '
                      'arterial en cada consulta.')
    elif 'E11.9' in codigos:
        partes.append('DBT tipo 2: control de glucemia y HbA1c trimestral.')
    if 'E78.5' in codigos:
        partes.append('Dislipemia en tratamiento.')
    if 'E66.9' in codigos:
        partes.append('Obesidad: plan de descenso de peso.')
    if 'J45' in codigos:
        partes.append('Asma: tener broncodilatador disponible; evitar '
                      'betabloqueantes no selectivos.')
    if 'F32.9' in codigos:
        partes.append('Depresión en seguimiento por salud mental.')
    if anios >= 65:
        partes.append('Adulto/a mayor: evaluar riesgo de caídas y '
                      'polifarmacia.')
    if anios < 18:
        partes.append('Paciente pediátrico/a: concurrir con adulto '
                      'responsable.')
    return '\n'.join(partes) or None


# ---------------------------------------------------------------------------
def leer_pacientes():
    if not os.path.exists(ARCHIVO):
        print('ERROR: no se encontró %s' % ARCHIVO)
        raise SystemExit(1)
    with open(ARCHIVO, encoding='utf-8') as archivo:
        return {d['id']: d['ref'].strip() for d in json.load(archivo)
                if d.get('ref')}


def completar(pool, idups):
    Patient = pool.get('gnuhealth.patient')
    Party = pool.get('party.party')
    Disease = pool.get('gnuhealth.patient.disease')
    Family = pool.get('gnuhealth.patient.family.diseases')
    Pathology = pool.get('gnuhealth.pathology')
    Occupation = pool.get('gnuhealth.occupation')
    Prof = pool.get('gnuhealth.healthprofessional')

    campos_paciente = set(Patient._fields)
    campos_party = set(Party._fields)

    codigos_necesarios = {a['codigo'] for a in ALERGIAS.values()}
    for lista in FAMILIA_POR_DIAGNOSTICO.values():
        codigos_necesarios.update(c for _, _, c in lista)
    codigos_necesarios.update(c for _, _, c, _ in FAMILIA_POBLACION)
    patologia = {p.code: p for p in Pathology.search(
        [('code', 'in', sorted(codigos_necesarios))])}
    for faltante in sorted(codigos_necesarios - set(patologia)):
        print('AVISO: el código CIE-10 %s no está en el catálogo, se omite'
              % faltante)

    ocupaciones = {o.code: o for o in Occupation.search([])}
    profesional = Prof.search([], order=[('id', 'ASC')], limit=1)
    profesional = profesional[0].id if profesional else None

    totales = dict(pacientes=0, marcadores=0, alergias=0, antecedentes=0,
                   personales=0, habitos=0, info_critica=0)

    for vm_id in sorted(idups):
        ref = idups[vm_id]
        encontrados = Patient.search([('party.ref', '=', ref)], limit=1)
        if not encontrados:
            print('VM %d (IDUP %s): no existe en esta base, se omite'
                  % (vm_id, ref))
            continue
        paciente = encontrados[0]
        party = paciente.party
        rnd = random.Random(zlib.crc32(ref.encode('utf-8')))
        anios = edad(party.dob)
        sexo = party.gender if party.gender in ('m', 'f') else 'f'
        codigos = {d.pathology.code for d in paciente.diseases
                   if d.pathology and d.is_active}
        codigos_todos = {d.pathology.code for d in paciente.diseases
                         if d.pathology}
        resumen = []

        # Medicamentos que ya usa (recetas + medicación habitual)
        usados = set()
        for med in paciente.medications:
            if med.medicament:
                usados.add((med.medicament.rec_name or '').lower())
        Order = pool.get('gnuhealth.prescription.order')
        for orden in Order.search([('patient', '=', paciente.id)]):
            for linea in orden.prescription_line:
                if linea.medicament:
                    usados.add((linea.medicament.rec_name or '').lower())

        valores_paciente = {}
        valores_party = {}

        # --- 2. Alergia --------------------------------------------------
        alergia = ALERGIAS.get(vm_id)
        if alergia and alergia['codigo'] in patologia:
            choca = [u for u in usados
                     if any(t in u for t in alergia['conflicto'])]
            ya_tiene = Disease.search_count([
                ('patient', '=', paciente.id), ('is_allergy', '=', True)])
            if choca:
                print('AVISO VM %d: no se asigna la alergia %s porque ya '
                      'tiene recetado %s' % (vm_id, alergia['codigo'], choca))
                alergia = None
            elif not ya_tiene:
                valores = {
                    'patient': paciente.id,
                    'pathology': patologia[alergia['codigo']].id,
                    'is_allergy': True,
                    'allergy_type': alergia['tipo'],
                    'disease_severity': alergia['severidad'],
                    'status': 'c',
                    'is_active': True,
                    'diagnosed_date': HOY - timedelta(
                        days=rnd.randint(400, 2500) if anios >= 4 else 200),
                    'short_comment': alergia['nota'],
                }
                if profesional:
                    valores['healthprof'] = profesional
                Disease.create([valores])
                totales['alergias'] += 1
                resumen.append('alergia %s' % alergia['codigo'])
        elif alergia:
            alergia = None

        # --- 1. Marcadores "Centrarse en" --------------------------------
        for codigo, campo in MARCADORES.items():
            if codigo in codigos and not getattr(paciente, campo):
                valores_paciente[campo] = True
        if alergia and alergia['severa'] and not paciente.crit_allergic:
            valores_paciente['crit_allergic'] = True
        marcados = sorted(k for k in valores_paciente if k.startswith('crit_'))
        if marcados:
            totales['marcadores'] += len(marcados)
            resumen.append('marcadores %s' % ','.join(
                m.replace('crit_', '') for m in marcados))

        # --- 3. Antecedentes familiares ----------------------------------
        if not paciente.family_history:
            antecedentes = []
            if anios >= 18:
                for codigo in sorted(codigos_todos):
                    antecedentes.extend(FAMILIA_POR_DIAGNOSTICO.get(codigo, []))
            elif 'J45' in codigos_todos:
                antecedentes.extend(FAMILIA_POR_DIAGNOSTICO['J45'])
            candidatos = [(p, r, c) for p, r, c, s in FAMILIA_POBLACION
                          if s is None or s == sexo]
            rnd.shuffle(candidatos)
            antecedentes.extend(candidatos[:2])
            vistos = set()
            nuevos = []
            for pariente, rama, codigo in antecedentes:
                if codigo not in patologia or (pariente, rama, codigo) in vistos:
                    continue
                vistos.add((pariente, rama, codigo))
                nuevos.append({'patient': paciente.id,
                               'disease': patologia[codigo].id,
                               'relative': pariente, 'xory': rama})
            if nuevos:
                Family.create(nuevos)
                totales['antecedentes'] += len(nuevos)
                resumen.append('%d antecedentes' % len(nuevos))

        # --- 4. Datos personales -----------------------------------------
        grupo, rh = elegir_ponderado(rnd, GRUPOS)
        if not paciente.blood_type:
            valores_paciente['blood_type'] = grupo
            if not paciente.rh:
                valores_paciente['rh'] = rh
        if 'hb' in campos_paciente and not paciente.hb:
            valores_paciente['hb'] = 'aa'
        if 'marital_status' in campos_party and not party.marital_status:
            valores_party['marital_status'] = estado_civil(rnd, anios)
        if 'education' in campos_party and not party.education:
            valores_party['education'] = educacion(rnd, anios)
        if 'occupation' in campos_party and not party.occupation:
            if 6 <= anios < 22:
                codigo_ocup = OCUPACION_ESTUDIANTE
            elif 22 <= anios < 65:
                codigo_ocup = rnd.choice(OCUPACIONES_ADULTOS[sexo])
            else:
                codigo_ocup = None   # menores de 6 y jubilados/as
            if codigo_ocup and codigo_ocup in ocupaciones:
                valores_party['occupation'] = ocupaciones[codigo_ocup].id
        cambios_personales = [k for k in ('blood_type', 'marital_status',
                                          'education', 'occupation')
                              if k in valores_paciente or k in valores_party]
        if cambios_personales:
            totales['personales'] += 1
            resumen.append('grupo %s%s' % (grupo, rh)
                           if 'blood_type' in valores_paciente
                           else 'datos personales')

        # --- 5. Hábitos --------------------------------------------------
        if ('sleep_hours' in campos_paciente and not paciente.sleep_hours
                and not paciente.number_of_meals):
            estilo, descripcion = habitos(rnd, anios, codigos_todos)
            valores_paciente.update(
                {k: v for k, v in estilo.items() if k in campos_paciente})
            totales['habitos'] += 1
            resumen.append(descripcion)
            if anios >= 65 and not party.occupation:
                general = (paciente.general_info or '').strip()
                if 'Jubilad' not in general:
                    valores_paciente['general_info'] = (
                        (general + '\n' if general else '')
                        + ('Jubilada.' if sexo == 'f' else 'Jubilado.'))

        # --- 6. Información crítica --------------------------------------
        if not (paciente.critical_info or '').strip():
            texto = texto_critico(anios, codigos_todos, alergia)
            if texto:
                valores_paciente['critical_info'] = texto
                totales['info_critica'] += 1

        if valores_party:
            Party.write([party], valores_party)
        if valores_paciente:
            Patient.write([paciente], valores_paciente)

        totales['pacientes'] += 1
        print('VM %3d %-28s %3d años %s | %s' % (
            vm_id, (party.rec_name or '')[:28], anios, sexo.upper(),
            '; '.join(resumen) or 'sin cambios'))

    return totales


def main():
    idups = leer_pacientes()

    Pool.start()
    pool = Pool(DB)
    pool.init()
    print()
    print('MODO: %s' % ('APLICAR CAMBIOS' if APLICAR else
                        'SIMULACIÓN (se hace todo y al final se deshace)'))
    print()
    with Transaction().start(DB, USUARIO) as transaction:
        User = pool.get('res.user')
        contexto = User.get_preferences(context_only=True)
        if not contexto.get('company'):
            print('ERROR: el usuario %d no tiene empresa asignada.' % USUARIO)
            transaction.rollback()
            raise SystemExit(1)
        try:
            with transaction.set_context(contexto):
                totales = completar(pool, idups)
        except Exception as error:
            transaction.rollback()
            print()
            print('ERROR: %s: %s' % (type(error).__name__, error))
            print('No se guardó nada.')
            raise SystemExit(1)
        print('-' * 100)
        for nombre, cantidad in totales.items():
            print('  %-14s %d' % (nombre, cantidad))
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
