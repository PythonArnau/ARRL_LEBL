from Fligths import read_bbdd, get_arrivals, read_sql, get_available_dates
from Distancias import LeaderFollower, export_pairs_to_excel, radar_sparation, loa_separation, wake_separation, export_pairs_to_csv
from geo_utils2 import latlon_to_xy
from Airspeed import get_ias, export_ias_to_excel, get_time_to_thr, export_time_to_thr_excel, export_flights_to_csv
import math
import os
from kml_export import export_callsign_kml
from datetime import date
from pathlib import Path


#Umbrales de las pistas (posicion de google earth)
THR_24R = latlon_to_xy(41 + 18/60 + 20.37/3600, 2 + 6/60 + 12.68/3600)
THR_06L = latlon_to_xy(41 + 17/60 + 41.70/3600, 2 + 4/60 + 19.97/3600)
THR_02 = latlon_to_xy(41 + 17/60 + 16.66/3600, 2 + 5/60 + 5.76/3600)
THR_20 = latlon_to_xy(41 + 18/60 + 32.85/3600, 2 + 5/60 + 40.51/3600)
THR_24L = latlon_to_xy(41.292218, 2.103282)
THR_06R = latlon_to_xy(41.282311, 2.074342)
THR = {

    "LEBL-24R": THR_24R,
    "LEBL-24L": THR_24L,
    "LEBL-06L": THR_06L,
    "LEBL-06R": THR_06R,
    "LEBL-02": THR_02,
    "LEBL-20": THR_20,
}

# Carpetas de salida
BASE_DIR = Path(__file__).resolve().parent
INPUTS_DIR = BASE_DIR / "inputs"
KML_DIR = BASE_DIR / "kml_inputs"

from datetime import datetime

# Mostrar fechas disponibles
fechas_disponibles = get_available_dates()

print("\nFechas disponibles en la base de datos:\n")
for f in fechas_disponibles:
    print(f)

# Leer fechas
fecha_inicio = datetime.strptime(
    input("\nFecha inicial (YYYY-MM-DD): "),
    "%Y-%m-%d"
).date()

fecha_fin = datetime.strptime(
    input("Fecha final (YYYY-MM-DD): "),
    "%Y-%m-%d"
).date()

if fecha_inicio > fecha_fin:
    fecha_inicio, fecha_fin = fecha_fin, fecha_inicio

# Filtrar las fechas existentes en la BD
fechas_seleccionadas = [
    f for f in fechas_disponibles
    if fecha_inicio <= f <= fecha_fin
]

if not fechas_seleccionadas:
    raise ValueError("No hay datos para ese rango de fechas.")

print("\nSe procesarán las siguientes fechas:")
for f in fechas_seleccionadas:
    print(f" - {f}")


for fecha in fechas_seleccionadas:

    fecha_str = fecha.strftime("%d_%m_%Y")

    print(f"\n========== {fecha_str} ==========")

    lista_vuelos, frustrades = read_bbdd(fecha)

    print("Vuelos procesados")

    arrivals = get_arrivals(lista_vuelos.values())

    print("Arrivals procesadas")

    pairs = LeaderFollower(arrivals, lista_vuelos, THR)

    print("Parejas procesadas")

    wake_check = wake_separation(pairs)
    radar_wake_check = radar_sparation(wake_check)
    loa_wake_radar_check = loa_separation(radar_wake_check)

    dists = [1, 2, 2.5, 3, 4, 5, 6, 7, 8, 9, 10]

    ias_arrivals = get_ias(arrivals, dists, THR)
    time_to_thr_arr = get_time_to_thr(ias_arrivals, dists, THR)

    export_pairs_to_csv(loa_wake_radar_check, str(INPUTS_DIR / f"{fecha_str}_Results_LEBL.csv"),frustrades)

    export_flights_to_csv(time_to_thr_arr, dists, str(INPUTS_DIR / f"{fecha_str}_Airspeed_Time_LEBL.csv"), frustrades)

    #export_callsign_kml(arrivals, "RYR994R", str(KML_DIR) + os.sep)