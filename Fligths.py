import mysql.connector
from dotenv import load_dotenv
import os
import re, io, csv
from datetime import datetime, timedelta
import numpy as np
import pandas as pd
import math
import zipfile
from geo_utils2 import xy_to_latlon
from collections import defaultdict


class FlightRecord:
    def __init__(self):

        #Record
        self.time: int = 0          #ToD [s]
        self.day: int = 0           #Dia: 2025-01-14 -> 20250114
        self.pos_x: float = 0.0     #Coordenada estereografica [nm]
        self.pos_y: float = 0.0     #Coordenada estereografica [nm]
        self.fl: float = 0.0        #Flight Level
        self.alt: float = 0.0       #Altitud [ft]
        self.bp: float = 0.0        #Barometric pressure
        self.gs: float = 0.0        #Ground speed
        self.ias: float = 0.0       #Indicated airspeed
        self.lat: float = 0.0       #Latitud [º]
        self.lon: float = 0.0       #Longitud [º]
        self.sensor: str = ""       #ADSB-BCN/Radar-BCN
        self.cont: str = ""         #Contador
        self.numfr: int = 0         #Contador de frustrada

        self.cum_dist: float = None


    def date_to_ToD(date_str):
        dt = datetime.strptime(date_str, "%Y-%m-%d %H:%M:%S.%f")

        day = int(dt.strftime("%Y%m%d"))
        tod = dt.hour * 3600 + dt.minute * 60 + dt.second

        return day, tod
        
class Flight:
    #Corresponde a todos los records de un mismo vuelo
    def __init__(self):
        #Plan de vuelo
        self.callsign: str = ""
        self.departure: str = ""
        self.arrival: str = ""
        self.arr_hour: str = ""
        self.thr_hour: str = ""
        self.thr_time: int = 0
        self.route: str = ""
        self.aircraft: str = ""
        self.wake: str = ""
        self.wake_recat: str = ""
        self.star: str = ""
        self.arr_runway: str = ""

        self.records = []

class Arrival:
    def __init__(self):
        self.callsign: str = ""
        self.runway: str = ""
        self.numfr: int = 0
        self.last_arr: bool = True
        self.thr_time: int = 0
        self.arr_hour: str = ""
        self.aircraft: str = ""

        self.records: list = []

        self.thr_reached: bool = False

        self.thr_record = None
        self.thr_dist = None
        self.mile4_record = None
        self.mile4_dist = None

        self.cum_dist: list = []
        self.ias_dict = {}
        self.time_to_thr_dict = {}
        self.gs_dict = {}


def _convert_sql_value(value):
    value = value.strip()

    if value.upper() == "NULL":
        return None

    if len(value) >= 2 and value[0] == "'" and value[-1] == "'":
        value = value[1:-1]

    return value

def _split_sql_rows(values_block):
    """
    Splits

    (...),(...),(...)

    into

    ["...", "...", "..."]

    respecting quoted strings.
    """

    rows = []

    depth = 0
    start = None
    in_string = False
    escape = False

    for i, c in enumerate(values_block):

        if escape:
            escape = False
            continue

        if c == "\\":
            escape = True
            continue

        if c == "'":
            in_string = not in_string

        if in_string:
            continue

        if c == "(":
            if depth == 0:
                start = i + 1
            depth += 1

        elif c == ")":
            depth -= 1
            if depth == 0:
                rows.append(values_block[start:i])

    return rows


def _parse_sql_row(row_text):
    """
    Uses Python CSV parser because SQL uses comma-separated values.
    """

    reader = csv.reader(
        io.StringIO(row_text),
        delimiter=',',
        quotechar="'",
        escapechar='\\'
    )

    row = next(reader)

    return [_convert_sql_value(x) for x in row]

def parse_datetime(s):
    s = s.strip("'")

    for fmt in (
        "%Y-%m-%d %H:%M:%S.%f",
        "%Y-%m-%d %H:%M:%S",
    ):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            pass

    raise ValueError(f"Cannot parse datetime: {s}")

def parse_datetime_2(s):

    if s is None:
        return None

    s = str(s).strip()          # elimina espacios
    s = s.strip("'")            # elimina comillas simples
    s = s.strip('"')            # por si acaso

    for fmt in (
        "%Y-%m-%d %H:%M:%S.%f",
        "%Y-%m-%d %H:%M:%S",
    ):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            pass

    raise ValueError(f"Cannot parse datetime: {repr(s)}")

def read_sql(sql_file, fecha):

    fecha_inicio = datetime.combine(fecha, datetime.min.time())
    fecha_fin = fecha_inicio + timedelta(days=1)

    vuelos = {}
    
    """with open(sql_file, encoding="utf8") as f:
        sql = f.read()"""

    with zipfile.ZipFile(sql_file, "r") as zip_file:
        sql_filename = zip_file.namelist()[0]

        with zip_file.open(sql_filename) as f:
            sql = f.read().decode("utf8")

    inserts = re.findall(
        r"INSERT INTO\s+`?arribades`?.*?VALUES\s*(.*?);",
        sql,
        flags=re.S | re.I,
    )

    print("INSERT statements:", len(inserts))

    for block in inserts:

        rows = _split_sql_rows(block)

        for row_txt in rows:

            values = _parse_sql_row(row_txt)

            row = {
                "Callsign": values[0],
                "Origen": values[1],
                "Desti": values[2],
                "HoraARR": values[3],
                "HoraTHR": values[4],
                "RutaSACTA": values[5],
                "Aeronau": values[6],
                "Estela": values[7],
                "EstelaRecat": values[8],
                "STAR": values[9],
                "PistaARR": values[10],
                "ToD": values[11],
                "X": float(values[12]),
                "Y": float(values[13]),
                "FL": float(values[14]) if values[14] is not None else 0.0,
                "ALT": float(values[15]) if values[15] is not None else 0.0,
                "BP": float(values[16]) if values[16] is not None else 0.0,
                "GS": float(values[17]) if values[17] is not None else 0.0,
                "IAS": float(values[18]) if values[18] is not None else 0.0,
                "lat": float(values[19]) if values[19] is not None else 0.0,
                "lon": float(values[20]) if values[20] is not None else 0.0,
                "Sensor": values[21],
                "Cont": values[22],
                "NumFR": int(values[23]) if values[23] is not None else 0,}

            hora_arr = parse_datetime(row["HoraARR"])

            if not (fecha_inicio <= hora_arr < fecha_fin):
                continue

            key = (row["Callsign"], row["HoraARR"])

            if key not in vuelos:

                flight = Flight()

                flight.callsign = row["Callsign"]
                flight.departure = row["Origen"]
                flight.arrival = row["Desti"]
                flight.arr_hour = row["HoraARR"]
                flight.thr_hour = row["HoraTHR"]
                flight.route = row["RutaSACTA"]
                flight.aircraft = row["Aeronau"]
                flight.wake = row["Estela"]
                flight.wake_recat = row["EstelaRecat"]
                flight.star = row["STAR"]
                flight.arr_runway = row["PistaARR"]

                _, thr = FlightRecord.date_to_ToD(row["HoraTHR"])
                flight.thr_time = thr

                vuelos[key] = flight

            rec = FlightRecord()

            rec.pos_x = row["X"]
            rec.pos_y = row["Y"]
            rec.fl = row["FL"]
            rec.alt = row["ALT"]
            rec.bp = row["BP"]
            rec.gs = row["GS"]
            rec.ias = row["IAS"]
            rec.lat = row["lat"]
            rec.lon = row["lon"]
            rec.sensor = row["Sensor"]
            rec.cont = row["Cont"]
            rec.numfr = row["NumFR"]

            day, tod = FlightRecord.date_to_ToD(row["ToD"])

            rec.day = day
            rec.time = tod

            vuelos[key].records.append(rec)

    print("Flights:", len(vuelos))

    return vuelos
def read_bbdd(fecha):

    load_dotenv()

    connection = mysql.connector.connect(
        host=os.getenv("DB_HOST"),
        user=os.getenv("DB_USER"),
        password=os.getenv("DB_PASSWORD"),
        database=os.getenv("DB_NAME"),
        port=3306
    )

    if not connection.is_connected():
        raise Exception("No se pudo conectar a la base de datos")

    print("Conexion correcta")

    fecha_inicio = datetime.combine(fecha, datetime.min.time())
    fecha_fin = fecha_inicio + timedelta(days=1)

    cursor = connection.cursor(dictionary=True)

    # ==========================================================
    # ARRIBADES
    # ==========================================================
    query_arribades = """
        SELECT *
        FROM arribades
        WHERE HoraARR >= %s
          AND HoraARR < %s
    """

    cursor.execute(query_arribades, (fecha_inicio, fecha_fin))
    rows = cursor.fetchall()

    print("NUMERO FILAS ARRIBADES:", len(rows))

    vuelos = {}

    for row in rows:

        flight_id = (row["Callsign"], row["HoraARR"])

        if flight_id not in vuelos:

            flight = Flight()
            flight.callsign = row["Callsign"]
            flight.departure = row["Origen"]
            flight.arrival = row["Desti"]
            flight.arr_hour = row["HoraARR"]
            flight.thr_hour = row["HoraTHR"]
            flight.route = row["RutaSACTA"]
            flight.aircraft = row["Aeronau"]
            flight.wake = row["Estela"]
            flight.wake_recat = row["EstelaRecat"]
            flight.star = row["STAR"]
            flight.arr_runway = row["PistaARR"]

            thrday, thrtime = FlightRecord.date_to_ToD(row["HoraTHR"])
            flight.thr_time = thrtime

            vuelos[flight_id] = flight

        rec = FlightRecord()
        rec.pos_x = row["X"]
        rec.pos_y = row["Y"]
        rec.fl = row["FL"]
        rec.alt = row["ALT"]
        rec.bp = row["BP"]
        rec.gs = row["GS"]
        rec.ias = row["IAS"]
        rec.lat = row["lat"]
        rec.lon = row["lon"]
        rec.sensor = row["Sensor"]
        rec.cont = row["Cont"]
        rec.numfr = row["NumFR"]

        day, time = FlightRecord.date_to_ToD(row["ToD"])
        rec.day = day
        rec.time = time

        vuelos[flight_id].records.append(rec)

    # ==========================================================
    # FRUSTRADES
    # ==========================================================
    query_frustrades = """
        SELECT *
        FROM frustrades
        WHERE HoraFR >= %s
          AND HoraFR < %s
    """

    cursor.execute(query_frustrades, (fecha_inicio, fecha_fin))
    rows_fr = cursor.fetchall()

    print("NUMERO FILAS FRUSTRADES:", len(rows_fr))

    frustrades = defaultdict(list)

    for row in rows_fr:

        callsign = row["Callsign"]
        hora_fr = parse_datetime_2(row["HoraFR"])
        
        tipo = row["Tipus"]
        if tipo:
            tipo = tipo.split(":")[0]

        frustrades[callsign].append((hora_fr, tipo))

    cursor.close()
    connection.close()

    print(f"Número de vuelos creados: {len(vuelos)}")
    print(f"Número de callsigns frustrados: {len(frustrades)}")

    return vuelos, frustrades



def get_available_dates():

    load_dotenv()

    connection = mysql.connector.connect(
        host=os.getenv("DB_HOST"),
        user=os.getenv("DB_USER"),
        password=os.getenv("DB_PASSWORD"),
        database=os.getenv("DB_NAME"),
        port=3306
    )

    cursor = connection.cursor()

    query = """
        SELECT DISTINCT DATE(HoraARR) AS fecha
        FROM arribades
        ORDER BY fecha
    """

    cursor.execute(query)

    fechas = [row[0] for row in cursor.fetchall()]

    cursor.close()
    connection.close()

    return fechas

def get_tipo_frustrada(callsign, hora_arr, frustrades):

    if callsign not in frustrades:
        return None

    hora_arr = parse_datetime(hora_arr)

    mejor_tipo = None
    mejor_dif = timedelta.max

    for hora_fr, tipo in frustrades[callsign]:

        # Solo frustradas anteriores a la llegada
        if hora_fr > hora_arr:
            continue

        dif = hora_arr - hora_fr

        if dif < mejor_dif:
            mejor_dif = dif
            mejor_tipo = tipo

    return mejor_tipo

def get_arrivals(flights):
    arrivals = []

    for flight in flights:
        rec_for_arr = {}
        order = []


        #Mirar crear arrival si existe frustrada o no
        for rec in flight.records:

            fr_index = rec.numfr

            if fr_index not in rec_for_arr:
                rec_for_arr[fr_index] = []
                order.append(fr_index)
            rec_for_arr[fr_index].append(rec)
        
        for i, fr_index in enumerate(order):
            arr = Arrival()
            arr.callsign = flight.callsign
            arr.arr_hour = flight.arr_hour
            arr.runway = flight.arr_runway
            arr.numfr = fr_index
            arr.aircraft = flight.aircraft
            arr.last_arr = (i == len(order) - 1)
            arr.thr_time = flight.thr_time
            arr.records = rec_for_arr[fr_index]
            arrivals.append(arr)

    #Eliminar vuelos con fallos ADS-B
    arrivals = remove_adsb(arrivals, "CCA845")

    #Eliminar aproximaciones duplicadas (misma trayectoria guardada dos veces)
    arrivals = remove_duplicate_arrivals(arrivals)

    #Interpolamos valores vacios en las arrivals
    for arr in arrivals:
        arr.records = interpolate_records(arr)
    
    print("Arrivals interpoladas")
    return arrivals

def interpolate_records(flights):
    
    records = flights.records
    #Si no hay suficientes records no interpolar
    if len(records) < 2:
        return list(records)
    
    #Interpolar IAS y GS que tienen valor 0.0
    for attr in ("ias", "gs"):
        originales = [getattr(rec, attr) if getattr(rec, attr) != 0.0 else np.nan for rec in records]
        filtradas = pd.Series(originales).interpolate(method='linear').bfill().ffill().values
        for rec, valor in zip(records, filtradas):
            setattr(rec, attr, float(valor))


    #Crear nuevos records interpolados
    new_record_list = []

    for i in range(len(records) - 1):
        r = records[i]
        r_next = records[i+1]

        new_record_list.append(r)

        diff = int(r_next.time - r.time)
        if diff > 1:

            dx_per_sec = (r_next.pos_x - r.pos_x)/diff
            dy_per_sec = (r_next.pos_y - r.pos_y)/diff
            dh_per_sec = (r_next.alt - r.alt)/diff
            dias_per_sec = (r_next.ias - r.ias)/diff
            dgs_per_sec = (r_next.gs - r.gs)/diff

            for s in range(1, diff):
                new_rec = FlightRecord()

                new_rec.pos_x = r.pos_x + (dx_per_sec*s)
                new_rec.pos_y = r.pos_y + (dy_per_sec*s)
                new_rec.alt = r.alt + (dh_per_sec*s)
                new_rec.ias = r.ias + (dias_per_sec*s)
                new_rec.gs = r.gs + (dgs_per_sec*s)

                new_rec.time = r.time + s
                new_rec.sensor = "INTERPOLATED"

                new_rec.day = r.day
                new_rec.numfr = r.numfr
                new_rec.cont = r.cont
                new_rec.bp = r.bp

                new_rec.lat, new_rec.lon = xy_to_latlon(new_rec.pos_x, new_rec.pos_y)

                new_record_list.append(new_rec)

    new_record_list.append(records[-1])

    return new_record_list

def remove_adsb(arrivals, callsign):
    
    #Elimina los records ADS-B de los vuelos con fallos en esos records

    for arr in arrivals:
        if arr.callsign == callsign:          
            new_rec = []
            
            for rec in arr.records:
                if rec.sensor != "ADSB-BCN":
                    new_rec.append(rec)
            
            arr.records = new_rec

    return arrivals

def remove_duplicate_arrivals(arrivals):
    """Elimina aproximaciones duplicadas del mismo indicativo (misma trayectoria registrada
    dos veces, p.ej. con otra HoraARR). Si no se eliminan, el vuelo aparece como líder y seguidor
    de sí mismo y la copia anterior se marca como frustrada. Se conserva la copia más completa."""
    by_callsign = {}
    for arr in arrivals:
        by_callsign.setdefault(arr.callsign, []).append(arr)

    duplicates = set()
    log = []
    for group in by_callsign.values():
        if len(group) < 2:
            continue
        kept = []
        # Se conserva la copia con más records; en empate, la de HoraARR más temprana
        for arr in sorted(group, key=lambda a: (-len(a.records), str(a.arr_hour))):
            original = next((k for k in kept if same_track(arr, k)), None)
            if original is None:
                kept.append(arr)
            else:
                duplicates.add(id(arr))
                log.append(f"  {arr.callsign}: se conserva HoraARR={original.arr_hour}, "
                           f"se elimina el duplicado HoraARR={arr.arr_hour}")

    if duplicates:
        print(f"Aproximaciones duplicadas eliminadas: {len(duplicates)}")
        print("\n".join(sorted(log)))
    return [a for a in arrivals if id(a) not in duplicates]

def same_track(a, b, max_dist_nm=0.5, min_overlap=0.5, time_tol=1):
    """True si dos aproximaciones son la misma trayectoria: coinciden en el tiempo (+-time_tol s)
    y en la posición (<= max_dist_nm). Una frustrada y su nueva aproximación NO coinciden en el
    tiempo (van separadas varios minutos), así que nunca se consideran duplicadas."""
    times_b = {r.time: r for r in b.records}
    common = close = 0
    for r in a.records:
        rb = next((times_b[t] for t in range(r.time - time_tol, r.time + time_tol + 1) if t in times_b), None)
        if rb is None:
            continue
        common += 1
        if math.hypot(r.pos_x - rb.pos_x, r.pos_y - rb.pos_y) <= max_dist_nm:
            close += 1
    shorter = min(len(a.records), len(b.records))
    return shorter > 0 and common / shorter >= min_overlap and close / common >= 0.9