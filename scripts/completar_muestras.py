# Completa la columna "Muestra" (specimen_type) de los pedidos de
# laboratorio (gnuhealth.patient.lab.test) que la tienen vacía.
#
# La muestra se deduce del tipo de estudio (test_type): por ejemplo un
# hemograma se hace en sangre entera con EDTA, una función renal en suero y
# un análisis de orina en orina de chorro medio. Los pedidos que ya tienen
# muestra cargada NO se tocan.
#
# SIMULACIÓN (por defecto): muestra qué cambiaría y deshace todo.
# Con --aplicar guarda los cambios.
#
# Ejecutar:
#   /opt/gnuhealth/his-50/venv/bin/python ~/scripts/completar_muestras.py
#   /opt/gnuhealth/his-50/venv/bin/python ~/scripts/completar_muestras.py --aplicar

import sys
import unicodedata

from trytond.config import config
config.update_etc('/opt/gnuhealth/his-50/etc/trytond.conf')

from trytond.pool import Pool
from trytond.transaction import Transaction

DB = 'health50'
USUARIO = 10   # admin_es
APLICAR = '--aplicar' in sys.argv

# (palabras clave en el nombre o código del estudio, muestra)
# Se evalúan en orden: gana la primera regla que coincide.
REGLAS = [
    (('orina', 'urin', 'urocultivo', 'sedimento'), 'Orina (chorro medio)'),
    (('heces', 'materia fecal', 'stool', 'feces', 'coprocultivo',
      'parasitolog'), 'Materia fecal'),
    (('hisopado', 'exudado', 'swab', 'faring'), 'Hisopado'),
    (('liquido cefalo', 'lcr', 'csf'), 'Líquido cefalorraquídeo'),
    (('hemograma', 'conteo total de sangre', 'complete blood', 'cbc',
      'hematolog', 'eritrosedimentacion', 'vsg', 'esr', 'grupo sanguineo',
      'blood group', 'hemoglobina glic', 'hba1c'),
     'Sangre entera (EDTA)'),
    (('coagul', 'protrombina', 'kptt', 'aptt', 'tp ', 'inr'),
     'Plasma citratado'),
    (('glucemia', 'glucosa', 'glucose'), 'Plasma (fluoruro)'),
    (('hepat', 'liver', 'renal', 'kidney', 'endocrin', 'tiroid', 'thyroid',
      'lipid', 'colesterol', 'cholesterol', 'perfil', 'electrolit',
      'ionograma', 'serolog', 'hormon', 'urea', 'creatinin'), 'Suero'),
]
MUESTRA_POR_DEFECTO = 'Sangre venosa'


def normalizar(texto):
    texto = unicodedata.normalize('NFKD', (texto or '').lower())
    return ''.join(c for c in texto if not unicodedata.combining(c))


def muestra_para(tipo):
    texto = ' %s %s ' % (normalizar(tipo.name), normalizar(tipo.code))
    for claves, muestra in REGLAS:
        if any(clave in texto for clave in claves):
            return muestra
    return MUESTRA_POR_DEFECTO


def completar(pool):
    LabTest = pool.get('gnuhealth.patient.lab.test')
    pedidos = LabTest.search([
        ['OR', ('specimen_type', '=', None), ('specimen_type', '=', '')],
        ], order=[('date', 'ASC')])

    por_muestra = {}
    resumen = {}
    for pedido in pedidos:
        if not pedido.test_type:
            continue
        muestra = muestra_para(pedido.test_type)
        por_muestra.setdefault(muestra, []).append(pedido)
        clave = (pedido.test_type.rec_name, muestra)
        resumen[clave] = resumen.get(clave, 0) + 1

    print('Pedidos sin muestra: %d' % len(pedidos))
    print()
    print('%-45s %-26s %s' % ('Estudio', 'Muestra asignada', 'Pedidos'))
    print('-' * 80)
    for (estudio, muestra), cantidad in sorted(resumen.items()):
        print('%-45s %-26s %d' % (estudio[:45], muestra, cantidad))

    for muestra, registros in por_muestra.items():
        LabTest.write(registros, {'specimen_type': muestra})
    return sum(len(r) for r in por_muestra.values())


def main():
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
        try:
            with transaction.set_context(contexto):
                cantidad = completar(pool)
        except Exception as error:
            transaction.rollback()
            print()
            print('ERROR: %s: %s' % (type(error).__name__, error))
            print('No se guardó nada.')
            raise SystemExit(1)
        print('-' * 80)
        print('Pedidos actualizados: %d' % cantidad)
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
