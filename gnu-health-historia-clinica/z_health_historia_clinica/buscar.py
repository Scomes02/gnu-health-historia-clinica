from trytond.model import ModelView, fields
from trytond.pyson import PYSONEncoder
from trytond.wizard import (
    Button, StateAction, StateTransition, StateView, Wizard)

SI_NO = [(None, 'Todos'), ('si', 'Sí'), ('no', 'No')]


class BuscarInicio(ModelView):
    'Buscar paciente'
    __name__ = 'z_health_historia_clinica.buscar.start'

    dni = fields.Char('DNI')
    nhc = fields.Char('N.º de historia clínica')
    apellido = fields.Char('Apellido')
    nombre = fields.Char('Nombre')
    hospitalizado = fields.Selection(SI_NO, 'Hospitalizado', sort=False)
    obito = fields.Selection(SI_NO, 'Óbito', sort=False)
    activo = fields.Selection(SI_NO, 'Activo', sort=False)


class BuscarPaciente(Wizard):
    'Buscar paciente'
    __name__ = 'z_health_historia_clinica.buscar'

    start = StateView(
        'z_health_historia_clinica.buscar.start',
        'z_health_historia_clinica.buscar_start_view_form', [
            Button('Cerrar', 'end', 'tryton-cancel'),
            Button('Mostrar todos', 'todos', 'tryton-list', validate=False),
            Button('Limpiar', 'limpiar', 'tryton-clear', validate=False),
            Button('Buscar', 'buscar', 'tryton-search', default=True),
            ])
    limpiar = StateTransition()
    buscar = StateAction('z_health_historia_clinica.action_z_historia_clinica')
    todos = StateAction('z_health_historia_clinica.action_z_historia_clinica')

    def default_start(self, fields):
        # Valores iniciales: campos vacíos y selectores en "Todos".
        return {}

    def transition_limpiar(self):
        # Vuelve al formulario con los valores iniciales.
        return 'start'

    def _dominio(self):
        inicio = self.start
        dominio = []

        def texto(valor):
            return (valor or '').strip()

        digitos = ''.join(c for c in texto(inicio.dni) if c.isdigit())
        if digitos:
            dominio.append(('hc_dni', 'ilike', '%' + digitos + '%'))
        if texto(inicio.nhc):
            dominio.append(('hc_nhc', 'ilike', '%' + texto(inicio.nhc) + '%'))
        if texto(inicio.apellido):
            dominio.append(
                ('party.lastname', 'ilike', '%' + texto(inicio.apellido) + '%'))
        if texto(inicio.nombre):
            dominio.append(
                ('party.name', 'ilike', '%' + texto(inicio.nombre) + '%'))
        filtros = (
            (inicio.hospitalizado, 'patient_status'),
            (inicio.obito, 'deceased'),
            (inicio.activo, 'active'),
            )
        for valor, campo in filtros:
            if valor == 'si':
                dominio.append((campo, '=', True))
            elif valor == 'no':
                dominio.append((campo, '=', False))
        return dominio

    def do_buscar(self, action):
        # La búsqueda es parcial: "bet" encuentra a "Betz".
        action['pyson_domain'] = PYSONEncoder().encode(self._dominio())
        return action, {}

    def do_todos(self, action):
        return action, {}
