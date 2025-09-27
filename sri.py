import os
import requests
import xml.etree.ElementTree as ET
import time
from concurrent.futures import ThreadPoolExecutor  # Para ejecutar consultas en paralelo

# ==============================
# BIENVENIDA EN CMD
# ==============================
def bienvenida():
    os.system('cls' if os.name == 'nt' else 'clear')
    print("="*60)
    print("╔════════════════════════════════════════════════╗")
    print("║              BIENVENIDO AL SCRIPT SRI          ║")
    print("║        Procesador de Comprobantes Electrónicos ║")
    print("╚════════════════════════════════════════════════╝")
    print("Autor: El David")
    print("Versión: 3.4 Mejorada")
    print("="*60)
    print("Iniciando proceso de consulta de comprobantes...\n")

bienvenida()

# ==============================
# VARIABLES
# ==============================
CARPETA_TXT = "./Emision"  # Carpeta "Emision" para los archivos TXT
CARPETA_BASE = "xmls"
CARPETA_FALLIDOS_SRI = "comprobantes_fallidos_sri"
CARPETA_FALLIDOS_LOCAL = "comprobantes_fallidos_local"
URL = "https://cel.sri.gob.ec/comprobantes-electronicos-ws/AutorizacionComprobantesOffline?wsdl"
TIMEOUT = 15
NUM_THREADS = 10  # Número de hilos para paralelizar las consultas

os.makedirs(CARPETA_BASE, exist_ok=True)
os.makedirs(CARPETA_FALLIDOS_SRI, exist_ok=True)
os.makedirs(CARPETA_FALLIDOS_LOCAL, exist_ok=True)

# ==============================
# FUNCIONES AUXILIARES
# ==============================
def validar_clave(clave):
    return len(clave) == 49 and clave.isdigit()

def consultar_sri(clave):
    body = f"""<?xml version="1.0" encoding="UTF-8"?>
    <soapenv:Envelope xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/"
                      xmlns:ec="http://ec.gob.sri.ws.autorizacion">
       <soapenv:Header/>
       <soapenv:Body>
          <ec:autorizacionComprobante>
             <claveAccesoComprobante>{clave}</claveAccesoComprobante>
          </ec:autorizacionComprobante>
       </soapenv:Body>
    </soapenv:Envelope>"""
    try:
        resp = requests.post(URL, data=body, headers={"Content-Type":"text/xml;charset=UTF-8"}, timeout=TIMEOUT)
        return resp.status_code, resp.text
    except Exception as e:
        return None, str(e)

def procesar_linea(encabezados, columnas):
    data = dict(zip(encabezados, columnas))
    
    # Buscar columna de clave de acceso dinámicamente
    clave = None
    for key in data:
        if "CLAVE" in key.upper() and "ACCESO" in key.upper():
            clave = data[key].strip()
            break
    
    if not clave:
        return "Clave no encontrada", data, None
    if not validar_clave(clave):
        return "Clave inválida", data, None
    
    status_code, xml_resp = consultar_sri(clave)
    if status_code != 200:
        return "Error de conexión", data, xml_resp
    
    try:
        root = ET.fromstring(xml_resp)
        num_comprobantes = root.findtext(".//numeroComprobantes")
        if num_comprobantes != "1":
            return "Comprobantes fallidos", data, xml_resp
        
        autorizacion = root.find(".//autorizacion")
        if autorizacion is None:
            return "Sin autorización", data, xml_resp
        
        return "Autorizado", data, ET.tostring(autorizacion, encoding="unicode")
    except ET.ParseError:
        return "Error de formato", data, xml_resp

# ==============================
# LEER TODOS LOS TXT EN LA CARPETA "Emision"
# ==============================
def procesar_archivo(TXT_FILE):
    print(f"Procesando archivo: {TXT_FILE}...")
    
    with open(os.path.join(CARPETA_TXT, TXT_FILE), "r", encoding="latin1") as f:
        lineas = [line.strip() for line in f.readlines() if line.strip()]  # Leer el archivo

    encabezados = lineas[0].split("\t")
    comprobantes = lineas[1:]
    
    resultados = []  # Guardar resultados de este archivo
    
    for linea in comprobantes:
        columnas = linea.split("\t")
        estado, data, xml = procesar_linea(encabezados, columnas)
        resultados.append((estado, data, xml))  # Almacenar resultados
        
        # Solo guardar XML si no existe previamente
        if estado == "Autorizado":
            tipo = data.get("TIPO_COMPROBANTE","desconocido")
            carpeta = f"{CARPETA_BASE}/{data.get('RUC_EMISOR','desconocido')}/{data.get('IDENTIFICACION_RECEPTOR','desconocido')}/{tipo}"
            os.makedirs(carpeta, exist_ok=True)
            archivo_xml = f"{carpeta}/{data.get('CLAVE_ACCESO')}.xml"
            if not os.path.exists(archivo_xml):  # Solo crearlo si no existe
                with open(archivo_xml, "w", encoding="utf-8") as f:
                    f.write(xml)
        else:
            # Usar las nuevas carpetas para comprobantes fallidos
            carpeta_err = CARPETA_FALLIDOS_SRI if "Error de conexión" in estado or "Error de formato" in estado or "Sin autorización" in estado else CARPETA_FALLIDOS_LOCAL
            os.makedirs(carpeta_err, exist_ok=True)
            clave_err = data.get("CLAVE_ACCESO", "sin_clave")
            archivo_xml = f"{carpeta_err}/{clave_err}.xml"
            if not os.path.exists(archivo_xml):  # Solo crearlo si no existe
                with open(archivo_xml, "w", encoding="utf-8") as f:
                    f.write(xml or "")
    return resultados  # Retornar resultados para el resumen

# ==============================
# EJECUTAR EL PROCESO EN PARALELO
# ==============================
start_time = time.time()  # Guardamos el tiempo de inicio

txt_files = [f for f in os.listdir(CARPETA_TXT) if f.endswith(".txt")]

resultados_totales = []

# Usamos ThreadPoolExecutor para paralelizar el procesamiento de archivos
with ThreadPoolExecutor(max_workers=NUM_THREADS) as executor:
    resultados_totales = executor.map(procesar_archivo, txt_files)

# ==============================
# RESUMEN FINAL
# ==============================
end_time = time.time()  # Guardamos el tiempo de finalización
elapsed_time = end_time - start_time  # Calculamos el tiempo transcurrido

# Combinar todos los resultados
resultados_totales = list(resultados_totales)
resultados_planos = [item for sublist in resultados_totales for item in sublist]

# Generar un reporte detallado de los errores
with open("reporte_errores.txt", "w", encoding="utf-8") as report_file:
    report_file.write("=== Reporte de Errores ===\n\n")
    for estado, data, _ in resultados_planos:
        report_file.write(f"Clave de acceso: {data.get('CLAVE_ACCESO', 'sin_clave')}\n")
        report_file.write(f"Estado: {estado}\n")
        report_file.write(f"Datos: {data}\n")
        report_file.write("="*50 + "\n")

# ==============================
# RESUMEN FINAL MEJORADO
# ==============================
end_time = time.time()  # Guardamos el tiempo de finalización
elapsed_time = end_time - start_time  # Calculamos el tiempo transcurrido

# Combinar todos los resultados
resultados_totales = list(resultados_totales)
resultados_planos = [item for sublist in resultados_totales for item in sublist]

# Generar un reporte detallado de los errores
with open("reporte_errores.txt", "w", encoding="utf-8") as report_file:
    report_file.write("=== Reporte de Errores ===\n\n")
    for estado, data, _ in resultados_planos:
        report_file.write(f"Clave de acceso: {data.get('CLAVE_ACCESO', 'sin_clave')}\n")
        report_file.write(f"Estado: {estado}\n")
        report_file.write(f"Datos: {data}\n")
        report_file.write("="*50 + "\n")

# Inicializar contadores
resumen_general = {}
emitidos_detalle = {}
recibidos_detalle = {}

emitidos = []
recibidos = []

for estado, data, _ in resultados_planos:
    # General
    resumen_general[estado] = resumen_general.get(estado, 0) + 1

    # Emitidos
    if data.get("RUC_EMISOR"):
        emitidos.append((estado, data))
        emitidos_detalle[estado] = emitidos_detalle.get(estado, 0) + 1

    # Recibidos
    if data.get("IDENTIFICACION_RECEPTOR"):
        recibidos.append((estado, data))
        recibidos_detalle[estado] = recibidos_detalle.get(estado, 0) + 1

# === MOSTRAR RESUMEN ===
print("\n=== RESUMEN GENERAL ===")
for estado, cantidad in resumen_general.items():
    print(f"{estado}: {cantidad} comprobantes")

print("\n--- Detalle Emitidos ---")
print(f"Total emitidos: {len(emitidos)}")
for estado, cantidad in emitidos_detalle.items():
    print(f"   - {estado}: {cantidad}")

print("\n--- Detalle Recibidos ---")
print(f"Total recibidos: {len(recibidos)}")
for estado, cantidad in recibidos_detalle.items():
    print(f"   - {estado}: {cantidad}")

# Tiempo de ejecución
print(f"\nTiempo total de ejecución: {elapsed_time:.2f} segundos.")