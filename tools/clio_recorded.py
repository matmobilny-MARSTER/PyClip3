"""Read existing engine measurement logs. No hardware transport or control."""
import argparse
import csv
from datetime import datetime
import io
import json
import re
from collections import Counter
from tools.clio_report import summarize
from tools.clio_view import PARAM_NAMES
from tools.clio_units import numeric

MAX_BYTES = 2*1024**2
MAX_ROWS = 20000
MAX_SAMPLES = 100000
UNKNOWN_ECU = "recorded-engine-unverified"

# Only explicit headers, not substring guesses. Location columns are never retained.
HEADERS = {
    "engine rpm(rpm)": ("engine_speed","rpm"),
    "engine coolant temperature(°c)": ("coolant_temperature","°C"),
    "engine coolant temperature(°f)": ("coolant_temperature","°F"),
    "intake air temperature(°c)": ("intake_air_temperature","°C"),
    "intake air temperature(°f)": ("intake_air_temperature","°F"),
    "intake manifold pressure(kpa)": ("manifold_pressure","kPa"),
    "intake manifold pressure(bar)": ("manifold_pressure","bar"),
    "intake manifold pressure(mbar)": ("manifold_pressure","mbar"),
    "voltage (control module)(v)": ("battery_voltage","V"),
    "throttle position(%)": ("throttle_position","%"),
}
MONTHS = {m.casefold():i+1 for i,m in enumerate(
    ("Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"))}
TORQUE_TIME = re.compile(r"(\d{1,2})-([A-Za-z]{3})-(\d{4}) (\d{2}):(\d{2}):(\d{2})(?:\.(\d{1,6}))?")
HEX = re.compile(r"(?:[0-9A-Fa-f]{2})(?: *[0-9A-Fa-f]{2})*")
# SAE J1979 current-data response payloads, with transport headers already removed.
PIDS = {
    0x05: ("coolant_temperature","°C",1,lambda b:b[0]-40),
    0x0C: ("engine_speed","rpm",2,lambda b:int.from_bytes(b,"big")/4),
    0x0F: ("intake_air_temperature","°C",1,lambda b:b[0]-40),
    0x0B: ("manifold_pressure","kPa",1,lambda b:b[0]),
    0x42: ("battery_voltage","V",2,lambda b:int.from_bytes(b,"big")/1000),
    0x06: ("fuel_trim_short","%",1,lambda b:(b[0]-128)*100/128),
    0x07: ("fuel_trim_long","%",1,lambda b:(b[0]-128)*100/128),
    0x11: ("throttle_position","%",1,lambda b:b[0]*100/255),
}

def payload_value(text):
    if not isinstance(text,str) or len(text)>64 or not HEX.fullmatch(text.strip()):
        raise ValueError("Malformed payload")
    b = bytes.fromhex(text)
    if len(b)<2 or b[0]!=0x41 or b[1] not in PIDS:
        raise ValueError("Unsupported response")
    key,unit,length,formula = PIDS[b[1]]
    if len(b)!=2+length:
        raise ValueError("Unexpected response length")
    return key,unit,formula(b[2:])

def timestamp(text):
    text = text.strip()
    m = TORQUE_TIME.fullmatch(text)
    if m:
        day,month,year,hour,minute,second,fraction = m.groups()
        if month.casefold() not in MONTHS:
            raise ValueError("Unknown month")
        return datetime(int(year),MONTHS[month.casefold()],int(day),
                        int(hour),int(minute),int(second),int((fraction or "").ljust(6,"0")))
    return datetime.fromisoformat(text)

def reader(text):
    if not isinstance(text,str) or len(text.encode("utf-8"))>MAX_BYTES or "\0" in text:
        raise ValueError("Log too large or malformed")
    r = csv.reader(io.StringIO(text.lstrip("\ufeff")),strict=True)
    try:
        header = next(r)
    except StopIteration:
        raise ValueError("Missing CSV header")
    if not header or len(header)>256:
        raise ValueError("Unsupported CSV header")
    norm = [x.strip().casefold().replace("º","°") for x in header]
    return norm,r

def sample(key,unit,value,t,source):
    return dict(key=key,unit=unit,value=value,t_s=t,quality="valid",
                ecu_id=UNKNOWN_ECU,source=source)

def output(samples,rejected,source,synthetic=False):
    return {"schema_version":1,"kind":"recorded_measurement_report",
            "source":source,"synthetic":synthetic,"physical_ecu_confirmed":False,
            "parameters":summarize(samples),"import_rejected":dict(rejected)}

def torque_report(text):
    header,r=reader(text)
    if header.count("device time")!=1:
        raise ValueError("Expected one Device Time column")
    ti=header.index("device time")
    columns=[(i,HEADERS[h]) for i,h in enumerate(header) if h in HEADERS]
    if not columns or len({key for _,(key,_) in columns})!=len(columns):
        raise ValueError("Missing or duplicate measurement columns")
    origin=previous=None
    samples=[]; rejected=Counter()
    for i,row in enumerate(r):
        if i>=MAX_ROWS:
            raise ValueError("Too many CSV rows")
        if len(row)!=len(header):
            rejected["row_width"]+=1
            continue
        if [x.strip().casefold().replace("º","°") for x in row]==header:
            rejected["repeated_header"]+=1
            continue
        try:
            t=timestamp(row[ti])
            if origin is not None:
                seconds=(t-origin).total_seconds()
                if t<previous:
                    rejected["time_reversal"]+=1
                    continue
            else:
                seconds=0
        except (ValueError,TypeError,OverflowError):
            rejected["invalid_time"]+=1
            continue
        origin=t if origin is None else origin
        previous=t
        for index,(key,unit) in columns:
            raw=row[index].strip()
            if raw in ("","-"):
                rejected["missing_value"]+=1
                continue
            try:
                value=float(raw)
                if not numeric(value): raise ValueError("Invalid value")
            except (ValueError,OverflowError):
                rejected["invalid_value"]+=1
                continue
            samples.append(sample(key,unit,value,seconds,"torque_csv"))
            if len(samples)>MAX_SAMPLES:
                raise ValueError("Too many samples")
    return output(samples,rejected,"torque_csv")

def payload_report(text,synthetic=False):
    header,r=reader(text)
    if header!=["time_s","payload"]:
        raise ValueError("Expected time_s,payload")
    samples=[]; rejected=Counter()
    source="synthetic_replay" if synthetic else "recorded_payload"
    for i,row in enumerate(r):
        if i>=MAX_ROWS: raise ValueError("Too many CSV rows")
        try:
            if len(row)!=2: raise ValueError("Row width")
            t=float(row[0])
            if not numeric(t) or t<0: raise ValueError("Invalid time")
            key,unit,value=payload_value(row[1])
            samples.append(sample(key,unit,value,t,source))
        except (ValueError,OverflowError):
            rejected["invalid_payload_row"]+=1
    return output(samples,rejected,source,synthetic)

def simulated_report():
    # Entirely fictional fixtures: identical data path as the recorded importer.
    return payload_report("time_s,payload\n0,41050A\n0,410C0000\n1,41050B\n1,410C0C80\n2,414230D4\n",True)

def report_text(report):
    lines=["SYMULACJA — dane fikcyjne" if report["synthetic"] else "Zapis pomiarów — offline",
           "Tożsamość fizycznego ECU niepotwierdzona. Brak transmisji do pojazdu.",""]
    for row in report["parameters"]["series"]:
        name=PARAM_NAMES.get(row["key"],row["key"])
        lines.extend([name,f"Średnia {row['mean']:.2f} {row['unit']} | min {row['minimum']:.2f} | max {row['maximum']:.2f}",
                      f"Próbki: {row['count']} | czas: {row['duration_s']:.1f} s",""])
    if not report["parameters"]["series"]:
        lines.append("Brak poprawnych pomiarów w zapisie.")
    rejected=sum(report["import_rejected"].values())+sum(report["parameters"]["rejected"].values())
    lines.append(f"Odrzucone rekordy/pola: {rejected}")
    return "\n".join(lines)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("format",choices=("torque","payload","simulation"))
    parser.add_argument("file",nargs="?")
    args=parser.parse_args()
    if args.format=="simulation":
        result=simulated_report()
    else:
        if not args.file: parser.error("Missing input file")
        with open(args.file,"rb") as f: raw=f.read(MAX_BYTES+1)
        if len(raw)>MAX_BYTES: parser.error("Input too large")
        text=raw.decode("utf-8-sig")
        result=torque_report(text) if args.format=="torque" else payload_report(text)
    print(json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False))

if __name__=="__main__":
    main()
