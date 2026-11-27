# KuttyPy pulse counter
import time, csv, statistics, struct
import serial, serial.tools.list_ports

PORT = None
DT = 3
N = 100
FILE = "QC=979k,Th=0.104V,Vbias=16.8V,DT,N=3,100.csv_counts.csv"

GETVER, READB, WRITEB = 1, 2, 3
PINB, DDRB = 0x36, 0x37
TCNT1L, TCNT1H, TCCR1B, TCCR1A = 0x4C, 0x4D, 0x4E, 0x4F


def find_port():
    for p in serial.tools.list_ports.comports():
        if "CH340" in p.description.upper():
            return p.device
    return None


def open_board(port):
    for baud in (9600, 38400):
        try:
            s = serial.Serial(port, baud, timeout=0.5)
        except Exception as e:
            print("  baud", baud, "-> Could not open port:", e)
            continue
        time.sleep(0.2)
        s.reset_input_buffer()
        s.write(bytes([GETVER]))
        r = s.read(1)
        print("  baud", baud, "-> reply:", r)
        if r and r[0] == 99:
            print("  Correct baud rate found:", baud)
            s.timeout = 1.0
            return s
        s.close()
    raise RuntimeError("No reply of 99 received at either baud rate")


def get_reg(s, reg):
    s.reset_input_buffer()
    s.write(struct.pack('BB', READB, reg))
    r = s.read(1)
    if not r:
        raise RuntimeError("get_reg: No response received from the board")
    return r[0]


def set_reg(s, reg, val):
    s.write(struct.pack('BBB', WRITEB, reg, val))
    s.read(1)  # Acknowledgement (if received)


def read_t1(s):
    lo = get_reg(s, TCNT1L)  # Read the low byte first
    hi = get_reg(s, TCNT1H)  # Then read the high byte
    return (hi << 8) | lo


# ---------- connect ----------
port = PORT or find_port()
if port is None:
    print("CH340 port not found. Connect the USB cable or set PORT = 'COM13'.")
    raise SystemExit
print("Port:", port)
board = open_board(port)
print("1) KuttyPy detected (version reply 99)")

# ---------- register read/write check ----------
set_reg(board, DDRB, 0x80)
back = get_reg(board, DDRB)
set_reg(board, DDRB, 0x00)
if back != 0x80:
    print("2) Register check FAIL (wrote 128, received", back, ")")
    print("   Send me this screenshot; the code may need to be fixed.")
    board.close()
    raise SystemExit
print("2) Register read/write check passed")

# ---------- counter setup ----------
set_reg(board, TCCR1A, 0)
set_reg(board, TCCR1B, 0)  # Stop the counter
set_reg(board, TCNT1H, 0)
set_reg(board, TCNT1L, 0)
set_reg(board, TCCR1B, 0b111)  # External clock T1 (PB1), rising edge
print("3) Counting started. Pulses should arrive at PB1...\n")

# ---------- data ----------
rows = []
try:
    prev = read_t1(board)
    t_prev = time.perf_counter()
    t_next = t_prev + DT
    for i in range(N):
        while time.perf_counter() < t_next:
            pass
        cur = read_t1(board)
        t = time.perf_counter()
        c = (cur - prev) & 0xFFFF
        rows.append((i, round(t - t_prev, 4), c))
        prev, t_prev = cur, t
        t_next += DT
        if i % 1 == 0:
            print("interval", i, "counts", c)
finally:
    set_reg(board, TCCR1B, 0)  # Stop the counter
    board.close()

with open(FILE, "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["interval_no", "actual_dt_s", "counts"])
    w.writerows(rows)

counts = [r[2] for r in rows]
mean = statistics.mean(counts)
var = statistics.variance(counts) if len(counts) > 1 else 0
print("\nMean     =", round(mean, 3), "counts per", DT, "s")
print("Variance =", round(var, 3))
if mean > 0:
    print("Variance/Mean =", round(var / mean, 3), "(For a Poisson distribution, this should be approximately 1)")
print("Rate     =", round(mean / DT, 2), "counts/s")
print("Data saved to", FILE)
