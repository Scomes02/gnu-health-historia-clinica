# Historia Clínica para GNU Health

Tres módulos de [GNU Health](https://www.gnuhealth.org/) (Tryton, Python) que agregan una **vista de historia clínica** al sistema hospitalario, sin modificar el código oficial: se instalan como módulos locales y extienden los modelos existentes.

Trabajo realizado **en equipo** durante la capacitación *Desarrollo de Software Aplicado a Sistemas de Gestión Hospitalaria y Tecnologías Biomédicas* (Programa Pre Enlace Plus, Hospital Universitario UNCuyo y Ministerio de Producción de Mendoza).

> Proyecto de aprendizaje. No está validado para uso clínico.
> Las capturas usan la base de demostración de GNU Health: todos los pacientes, médicos y datos son ficticios.

## Qué hace

- **Lista de pacientes** con DNI, identidad de género, sexo al nacer, edad y estados de hospitalización y óbito.
- **Ficha de historia clínica** con datos de identidad, peso, talla e IMC, y un banner de **alergia crítica**.
- **Pestañas**: Antecedentes (problemas activos, patológicos, familiares y quirúrgicos), Consultas, Recetas, Laboratorio, Imágenes y Vacunación.
- **Buscador** por DNI (con o sin puntos), número de historia clínica, apellido y nombre, con filtros de hospitalizado, óbito y activo.
- **HCOP**: marca las condiciones que forman parte de los problemas relevantes activos.

## Módulos

| Carpeta | Descripción |
|---|---|
| `z_health_hcop` | Agrega el indicador HCOP a las enfermedades del paciente. |
| `z_health_patient_id` | Agrega la pestaña de identificación a la ficha del paciente. |
| `z_health_historia_clinica` | Módulo principal: vistas de historia clínica, listas por sección, buscador (asistente) y reglas de presentación. Depende de los dos anteriores y de `health`, `health_surgery`, `health_lab`, `health_imaging` y `health_inpatient`. |

## Scripts de carga de datos

La carpeta `scripts/` tiene los scripts que se usaron para poblar la base de demostración (se ejecutan con el entorno de `trytond`; sin `--aplicar` solo simulan):

- `crear_pacientes.py`: crea personas y pacientes de demostración.
- `cargar_historias.py` y `completar_hc_extras.py`: cargan antecedentes, consultas, recetas, laboratorio y vacunas.
- `completar_muestras.py`: completa las muestras de laboratorio.

Los datos de pacientes (`pacientes_vm.json`) no se incluyen en el repositorio.

## Requisitos

- GNU Health HIS 5.0 (Tryton 7.0) con PostgreSQL.
- Los módulos oficiales `health`, `health_surgery`, `health_lab`, `health_imaging` y `health_inpatient` instalados.

## Instalación

1. Copiá las tres carpetas `z_health_*` a la carpeta de módulos locales de tu instalación de GNU Health.
2. Activá los módulos en el cliente (**Administración → Módulos**) o actualizalos con `trytond-admin`.
3. Reiniciá el servidor y abrí **Salud → Historia Clínica**.

## Capturas

| | |
|---|---|
| ![Lista](docs/capturas/01-lista-de-pacientes.jpeg) | ![Ficha](docs/capturas/02-ficha-con-alerta-de-alergia.jpeg) |
| ![Antecedentes](docs/capturas/03-antecedentes.jpeg) | ![Consultas](docs/capturas/04-consultas.jpeg) |
| ![Recetas](docs/capturas/05-recetas.jpeg) | ![Laboratorio](docs/capturas/06-laboratorio.jpeg) |
| ![Vacunación](docs/capturas/07-vacunacion.jpeg) | ![Buscador](docs/capturas/08-buscador.jpeg) |

## Licencia

GPL-3.0, la misma que GNU Health.
