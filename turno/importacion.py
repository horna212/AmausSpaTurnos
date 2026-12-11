"""Importación masiva de colaboradores desde una planilla Excel (.xlsx) o un archivo CSV.

Flujo en dos pasos: primero se revisa el archivo fila por fila (sin guardar nada) y el administrador
ve qué filas se crearán y cuáles tienen errores; luego confirma y se crean las fichas con su cuenta.
Cada fila se valida con el mismo formulario del alta individual, de modo que las reglas son idénticas."""
import csv
import io
import unicodedata

from .forms import AltaColaboradorForm
from .models import Empleado
from . import services as S

MAX_BYTES = 2 * 1024 * 1024
MAX_FILAS = 500
COLUMNAS = ['rut', 'nombre', 'sucursal', 'cargo', 'jornada', 'correo', 'rol']
TITULOS = ['RUT', 'Nombre completo', 'Sucursal', 'Cargo', 'Jornada', 'Correo', 'Rol']
ALIAS = {
    'rut': 'rut', 'run': 'rut',
    'nombre': 'nombre', 'nombre completo': 'nombre', 'nombres': 'nombre',
    'sucursal': 'sucursal', 'local': 'sucursal',
    'cargo': 'cargo', 'cargo operativo': 'cargo',
    'jornada': 'jornada', 'tipo de jornada': 'jornada', 'tipo jornada': 'jornada',
    'correo': 'correo', 'correo electronico': 'correo', 'email': 'correo', 'e-mail': 'correo', 'mail': 'correo',
    'rol': 'rol', 'rol de acceso': 'rol',
}
ROLES_IMPORTABLES = {'operario': 'Operario', 'colaborador': 'Operario', 'supervisor': 'Supervisor'}


def _norm(texto):
    texto = unicodedata.normalize('NFKD', str(texto or '')).encode('ascii', 'ignore').decode()
    return ' '.join(texto.lower().replace('_', ' ').split())


def _jornada(valor):
    v = _norm(valor).replace(' ', '').replace('-', '')
    if v in ('ft', 'fulltime', 'completa', 'jornadacompleta', '40', '42', 'fulltime(40hrs)'):
        return 'FT'
    if v in ('pt30', '30', 'parttime30', 'parcial30', 'parttime(30hrs)'):
        return 'PT30'
    if v in ('pt20', '20', 'parttime20', 'parcial20', 'parttime(20hrs)'):
        return 'PT20'
    return None


def _filas_csv(datos):
    try:
        texto = datos.decode('utf-8-sig')
    except UnicodeDecodeError:
        texto = datos.decode('latin-1')  # CSV guardado por Excel en Windows
    try:
        dialecto = csv.Sniffer().sniff(texto[:4096], delimiters=';,\t')
    except csv.Error:
        class dialecto(csv.excel):
            delimiter = ';' if texto.count(';') > texto.count(',') else ','
    return [list(f) for f in csv.reader(io.StringIO(texto), dialecto)]


def _filas_xlsx(datos):
    from openpyxl import load_workbook
    try:
        libro = load_workbook(io.BytesIO(datos), read_only=True, data_only=True)
    except Exception:
        raise S.ErrorNegocio('No se pudo leer la planilla. Guárdela como Excel (.xlsx) o CSV e inténtelo otra vez.', 'VALIDACION')
    hoja = libro.worksheets[0]
    filas = [['' if c is None else str(c).strip() for c in fila] for fila in hoja.iter_rows(values_only=True)]
    libro.close()
    return filas


def leer(archivo):
    """Devuelve una lista de dicts con las columnas conocidas y el número de fila de la planilla."""
    if archivo is None:
        raise S.ErrorNegocio('Seleccione una planilla Excel (.xlsx) o un archivo CSV.', 'VALIDACION')
    datos = archivo.read(MAX_BYTES + 1)
    if len(datos) > MAX_BYTES:
        raise S.ErrorNegocio('El archivo no puede pesar más de 2 MB.', 'VALIDACION')
    if datos[:4] == b'PK\x03\x04':
        filas = _filas_xlsx(datos)
    elif (archivo.name or '').lower().endswith(('.xls', '.xlsm', '.ods')):
        raise S.ErrorNegocio('Guarde la planilla como Excel (.xlsx) o CSV.', 'VALIDACION')
    else:
        filas = _filas_csv(datos)
    # encabezado: la primera fila con alguna columna reconocida
    for i, fila in enumerate(filas[:10]):
        mapa = {k: ALIAS[_norm(c)] for k, c in enumerate(fila) if _norm(c) in ALIAS}
        if {'rut', 'nombre'} <= set(mapa.values()):
            break
    else:
        raise S.ErrorNegocio('No se encontró la fila de encabezados (RUT, Nombre completo, Sucursal, Cargo, Jornada, Correo, Rol). '
                             'Use la plantilla de importación.', 'VALIDACION')
    resultado = []
    for numero, fila in enumerate(filas[i + 1:], start=i + 2):
        valores = {campo: (fila[k].strip() if k < len(fila) else '') for k, campo in mapa.items()}
        if not any(valores.values()):
            continue
        valores['fila'] = numero
        resultado.append(valores)
    if not resultado:
        raise S.ErrorNegocio('La planilla no tiene colaboradores bajo los encabezados.', 'VALIDACION')
    if len(resultado) > MAX_FILAS:
        raise S.ErrorNegocio(f'Se pueden importar hasta {MAX_FILAS} colaboradores por archivo.', 'VALIDACION')
    return resultado


def formulario(valores):
    """Formulario de alta individual equivalente a una fila de la planilla."""
    correo = valores.get('correo', '').strip()
    rol_texto = _norm(valores.get('rol')) or 'operario'
    return AltaColaboradorForm({
        'rut': valores.get('rut', ''), 'nombre_completo': valores.get('nombre', ''),
        'sucursal': valores.get('sucursal', ''), 'cargo_operativo': valores.get('cargo', ''),
        'tipo_jornada': _jornada(valores.get('jornada')) or valores.get('jornada', ''),
        'email': correo, 'rol': ROLES_IMPORTABLES.get(rol_texto, valores.get('rol', '')),
        'metodo': 'invitacion' if correo else 'temporal',
    })


def revisar(filas):
    """Valida cada fila sin guardar. Devuelve (validas, errores) para mostrar la vista previa."""
    validas, errores, vistos = [], [], {}
    for valores in filas:
        form = formulario(valores)
        problemas = []
        if not form.is_valid():
            for campo, lista in form.errors.items():
                for e in lista:
                    if campo == 'tipo_jornada':
                        e = 'Jornada no reconocida: use FT, PT30 o PT20.'
                    elif campo == 'rol':
                        e = 'Rol no válido: use Operario o Supervisor.'
                    elif campo == 'email' and 'invitación' not in e:
                        e = 'Correo no válido.'
                    problemas.append(e)
        else:
            rut = form.cleaned_data['rut']
            if rut in vistos:
                problemas.append(f'RUT repetido en la planilla (fila {vistos[rut]}).')
            vistos.setdefault(rut, valores['fila'])
        fila = {'fila': valores['fila'], 'rut': valores.get('rut', ''), 'nombre': valores.get('nombre', ''),
                'sucursal': valores.get('sucursal', ''), 'cargo': valores.get('cargo', ''),
                'jornada': dict(Empleado.TIPO_JORNADA).get(_jornada(valores.get('jornada')), valores.get('jornada', '')),
                'correo': valores.get('correo', ''), 'rol': form.cleaned_data.get('rol') if form.is_valid() else valores.get('rol', ''),
                'metodo': 'Invitación por correo' if valores.get('correo') else 'Contraseña temporal'}
        if problemas:
            errores.append({**fila, 'errores': list(dict.fromkeys(problemas))})
        else:
            validas.append({**fila, 'valores': {k: v for k, v in valores.items() if k != 'fila'}})
    return validas, errores


def plantilla():
    """Planilla Excel de ejemplo con las columnas, listas desplegables e instrucciones."""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    from openpyxl.worksheet.datavalidation import DataValidation
    libro = Workbook()
    hoja = libro.active
    hoja.title = 'Colaboradores'
    hoja.append(TITULOS)
    hoja.append(['12345678-5', 'Nombre Apellido Ejemplo', 'Local Centro', 'Cocina', 'FT', 'nombre@correo.cl', 'Operario'])
    for celda in hoja[1]:
        celda.font = Font(bold=True, color='FFFFFF')
        celda.fill = PatternFill('solid', fgColor='1E40AF')
    for col, ancho in zip('ABCDEFG', [14, 32, 18, 16, 10, 30, 12]):
        hoja.column_dimensions[col].width = ancho
    hoja.freeze_panes = 'A2'
    for col, opciones in (('E', '"FT,PT30,PT20"'), ('G', '"Operario,Supervisor"')):
        dv = DataValidation(type='list', formula1=opciones, allow_blank=True)
        hoja.add_data_validation(dv)
        dv.add(f'{col}2:{col}{MAX_FILAS + 1}')
    ayuda = libro.create_sheet('Instrucciones')
    for linea in [
        'Importación de colaboradores - Amaus Turnos',
        '',
        'Complete una fila por colaborador en la hoja «Colaboradores» y borre la fila de ejemplo.',
        'RUT: con guion y dígito verificador (por ejemplo 12345678-5). Será el usuario de acceso.',
        'Jornada: FT (40 h), PT30 (30 h) o PT20 (20 h).',
        'Correo: si lo completa, el colaborador recibe una invitación para crear su contraseña.',
        'Si lo deja vacío, se genera una contraseña temporal que se muestra una sola vez al importar.',
        'Rol: Operario o Supervisor (vacío = Operario). Los administradores se crean uno a uno.',
        f'Máximo {MAX_FILAS} colaboradores por archivo. También se acepta CSV con las mismas columnas.',
    ]:
        ayuda.append([linea])
    ayuda['A1'].font = Font(bold=True, size=13)
    ayuda.column_dimensions['A'].width = 100
    salida = io.BytesIO()
    libro.save(salida)
    return salida.getvalue()
