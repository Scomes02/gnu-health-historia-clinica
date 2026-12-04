# Crea en este servidor los pacientes exportados desde la VM.
#
# Lee ~/scripts/pacientes_vm.json (exportado con psql en la VM) y, por cada
# persona, crea la persona (party) y su paciente con el mismo nombre, IDUP,
# género, fecha de nacimiento y documentos alternativos (DNI) que en la VM.
#
# SIMULACIÓN (por defecto): crea todo dentro de una transacción y al final la
# DESHACE, de modo que no queda nada guardado pero se comprueban todas las
# validaciones. Con --aplicar guarda los cambios.
#
# En el servidor está activo persona_datos_obligatorios, que exige apellido,
# email, teléfono y domicilio con calle. Como en la VM no existen, se generan
# valores ficticios estables a partir del IDUP (ver datos_contacto()); a los
# pacientes sin apellido se les asigna uno de la lista APELLIDOS.
#
# Seguridad:
#   * Si el IDUP ya existe en este servidor y es la MISMA persona (mismo
#     nombre), no se crea nada para ella.
#   * Si el IDUP ya existe y es OTRA persona, se aborta todo sin guardar.
#   * Los IDs de este servidor van a ser distintos a los de la VM: por eso
#     cargar_historias.py busca estos pacientes por IDUP usando el mismo JSON.
#
# Ejecutar en el servidor:
#   /opt/gnuhealth/his-50/venv/bin/python ~/scripts/crear_pacientes.py
#   /opt/gnuhealth/his-50/venv/bin/python ~/scripts/crear_pacientes.py --aplicar

import json
import os
import sys
import unicodedata
import zlib
from datetime import date

from trytond.config import config
config.update_etc('/opt/gnuhealth/his-50/etc/trytond.conf')

from trytond.pool import Pool
from trytond.transaction import Transaction

DB = 'health50'
USUARIO = 10   # admin_es, el usuario con el que se abre el cliente
APLICAR = '--aplicar' in sys.argv
ARCHIVO = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), 'pacientes_vm.json')

GENEROS_VALIDOS = {'m', 'f', 'nb', 'other', 'nd', 'u'}

# ---------------------------------------------------------------------------
# Datos ficticios para cumplir con persona_datos_obligatorios (activo en el
# servidor): toda persona necesita apellido, email, teléfono y domicilio con
# calle. En la VM estos pacientes no los tienen. Los valores se eligen a
# partir del IDUP, así que cada corrida genera siempre los mismos.
# ---------------------------------------------------------------------------
APELLIDOS = ['González', 'Rodríguez', 'Fernández', 'López', 'Martínez',
             'Pérez', 'Gómez', 'Sánchez', 'Romero', 'Díaz', 'Álvarez',
             'Torres', 'Ruiz', 'Ramírez', 'Flores', 'Benítez', 'Acosta',
             'Medina', 'Herrera', 'Suárez']
CALLES = ['Av. San Martín', 'Av. Las Heras', 'Belgrano', 'Godoy Cruz',
          'Paso de los Andes', 'Colón', 'Patricias Mendocinas', 'Rivadavia',
          'Sarmiento', 'Chile', 'Perú', 'Buenos Aires', 'Mitre', 'Lavalle',
          'Necochea', 'Emilio Civit']
DOMINIO_EMAIL = 'example.com'   # dominio reservado para ejemplos (RFC 2606)
CIUDAD = 'Mendoza'
CODIGO_POSTAL = '5500'


def semilla(ref):
    # Número estable a partir del IDUP (mismo IDUP -> mismos datos).
    return zlib.crc32(ref.encode('utf-8'))


def sin_acentos(texto):
    texto = unicodedata.normalize('NFKD', texto)
    texto = ''.join(c for c in texto if not unicodedata.combining(c))
    return ''.join(c if c.isalnum() else '.' for c in texto.lower()).strip('.')


def datos_contacto(ref, nombre, apellido):
    n = semilla(ref)
    usuario = '%s.%s' % (sin_acentos(nombre).split('.')[0],
                         sin_acentos(apellido).split('.')[0])
    return {
        'email': '%s.%s@%s' % (usuario, ref.lower(), DOMINIO_EMAIL),
        # Mendoza: fijo +54 261 4xx-xxxx, móvil +54 9 261 5xx-xxxx
        'telefono': '+54 261 4%06d' % (n % 1000000),
        'movil': '+54 9 261 5%06d' % ((n // 7) % 1000000),
        'calle': '%s %d' % (CALLES[n % len(CALLES)], 100 + n % 3900),
    }


def leer_datos():
    if not os.path.exists(ARCHIVO):
        print('ERROR: no se encontró %s' % ARCHIVO)
        print('Exportalo primero desde la VM (ver instrucciones).')
        raise SystemExit(1)
    with open(ARCHIVO, encoding='utf-8') as archivo:
        datos = json.load(archivo)
    if not datos:
        print('ERROR: %s está vacío.' % ARCHIVO)
        raise SystemExit(1)
    return datos


def crear(pool, datos):
    Party = pool.get('party.party')
    Patient = pool.get('gnuhealth.patient')
    Country = pool.get('country.country')

    argentina = Country.search([('code', '=', 'AR')], limit=1)
    argentina = argentina[0].id if argentina else None

    creados = existentes = 0
    for d in datos:
        ref = (d.get('ref') or '').strip()
        nombre = (d.get('name') or '').strip()
        apellido = (d.get('lastname') or '').strip()
        apellido_inventado = False
        if ref and not apellido:
            apellido = APELLIDOS[semilla(ref) % len(APELLIDOS)]
            apellido_inventado = True
        etiqueta = ('%s %s' % (nombre, apellido)).strip()

        if not ref or not nombre:
            print('  VM %3d: sin IDUP o sin nombre, se omite' % d['id'])
            continue

        encontrados = Party.search([('ref', '=', ref)], limit=1)
        if encontrados:
            party = encontrados[0]
            if (party.name or '').strip().lower() != nombre.lower():
                raise RuntimeError(
                    'el IDUP %s ya existe en este servidor y es de otra '
                    'persona (%s), no de %s' % (ref, party.rec_name, etiqueta))
            paciente = Patient.search([('party', '=', party.id)], limit=1)
            if paciente:
                print('  VM %3d %-24s IDUP %-10s -> ya existe (paciente %d), '
                      'se omite' % (d['id'], etiqueta[:24], ref, paciente[0].id))
                existentes += 1
                continue
        else:
            genero = d.get('gender')
            if genero not in GENEROS_VALIDOS:
                print('  AVISO VM %d: género vacío o desconocido, se usa '
                      '"u" (desconocido)' % d['id'])
                genero = 'u'
            valores = {
                'name': nombre,
                'is_person': True,
                'is_patient': True,
                'ref': ref,
                'gender': genero,
                # fed_country hace falta para que GNU Health pueda generar
                # la cuenta de federación si no le pasamos una.
                'fed_country': None,
                # El paciente se crea explícitamente más abajo.
                'create_target': False,
            }
            valores['lastname'] = apellido

            # Email, teléfono, móvil y domicilio (persona_datos_obligatorios)
            contacto = datos_contacto(ref, nombre, apellido)
            valores['contact_mechanisms'] = [('create', [
                {'type': 'email', 'value': contacto['email']},
                {'type': 'phone', 'value': contacto['telefono']},
                {'type': 'mobile', 'value': contacto['movil']},
            ])]
            domicilio = {
                'street': contacto['calle'],
                'city': CIUDAD,
                'postal_code': CODIGO_POSTAL,
            }
            if argentina:
                domicilio['country'] = argentina
            valores['addresses'] = [('create', [domicilio])]

            if d.get('dob'):
                valores['dob'] = date.fromisoformat(d['dob'][:10])

            # Cuenta de federación: la de la VM, salvo que ya esté usada acá
            # (es única). En ese caso GNU Health genera una nueva.
            federacion = (d.get('federation_account') or '').strip()
            if federacion and not Party.search_count(
                    [('federation_account', '=', federacion)]):
                valores['federation_account'] = federacion

            documentos = [a for a in (d.get('alt_ids') or []) if a.get('code')]
            if documentos:
                valores['alternative_identification'] = True
                valores['alternative_ids'] = [('create', [{
                    'code': a['code'],
                    'alternative_id_type': a.get('type') or 'other',
                    'other_alternative_id_type': a.get('other'),
                } for a in documentos])]

            # De a uno: Party.create de GNU Health está pensado para un
            # registro por llamada.
            party, = Party.create([valores])

        paciente, = Patient.create([{'party': party.id}])
        print('  VM %3d %-24s IDUP %-10s -> paciente %d creado%s' % (
            d['id'], etiqueta[:24], ref, paciente.id,
            ' (apellido inventado)' if apellido_inventado else ''))
        creados += 1

    return creados, existentes


def main():
    datos = leer_datos()

    Pool.start()
    pool = Pool(DB)
    pool.init()
    print()
    print('MODO: %s' % ('APLICAR CAMBIOS' if APLICAR else
                        'SIMULACIÓN (se crea todo y al final se deshace)'))
    print('Archivo: %s (%d personas)' % (ARCHIVO, len(datos)))
    print()
    with Transaction().start(DB, USUARIO) as transaction:
        # Preferencias del usuario en el contexto (empresa, idioma...),
        # igual que el cliente al iniciar sesión.
        User = pool.get('res.user')
        contexto = User.get_preferences(context_only=True)
        if not contexto.get('company'):
            print('ERROR: el usuario %d no tiene empresa asignada.' % USUARIO)
            print('No se guardó nada.')
            transaction.rollback()
            raise SystemExit(1)
        try:
            with transaction.set_context(contexto):
                creados, existentes = crear(pool, datos)
        except Exception as error:
            transaction.rollback()
            print()
            print('ERROR: %s: %s' % (type(error).__name__, error))
            print('No se guardó nada.')
            raise SystemExit(1)
        print('-' * 100)
        print('  creados       %d' % creados)
        print('  ya existían   %d' % existentes)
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
