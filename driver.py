# driver.py
# written by Arisha Zakry
# Date: 2026-11-24
import subprocess
import mirage_scan
import logging

#=================================================================
#                       TESTING
#=================================================================
"""
def test_rtl_sdr():
    print("Testing RTL-SDR dongle...")

    try:
        result = subprocess.run(
            ["rtl_test", "-t"],
            capture_output=True,
            text=True,
            timeout=5
        )

        output = result.stdout + result.stderr
        # parse output for potential errors, non-exhaustive list of common errors
        error_messages = [
            "No supported devices found",
            "usb_open error",
            "usb_claim_interface error",
            "Failed to open rtlsdr device"
        ]

        if any(error in output for error in error_messages):
            return False, f"Hardware/Driver Error: \n{output.strip()}"

        if "Found" in output and ("Using device" in output or "Found" in output):
            return True, "RTL-SDR dongle is working properly."

        return False, f"Unexpected output: \n{output.strip()}"

    except FileNotFoundError:
        return False, "rtl_test command not found. Please ensure RTL-SDR tools are installed."
    except subprocess.TimeoutExpired:
        return False, "rtl_test command timed out. Please check your RTL-SDR dongle connection, device also may be hung or busy."
    except Exception as e:
        return False, f"An unexpected error occured: {str(e)}"

# ==================================================================
#                            SCANNING
# =================================================================="""




logging.basicConfig(level=logging.INFO)   # scan progress goes to the "mirage_scan" logger

# 1. Reference list: licensed stations within 120 km of central Ann Arbor (needs internet).
#    Save it once and reuse the CSV for later runs.
stations = mirage_scan.fetch_station_list(42.2808, -83.7430, radius_km=120, save_to="stations.csv")
# stations = mirage_scan.load_station_list("stations.csv")

# 2. Scan (both methods, both bands)
result = mirage_scan.run_scan(stations=stations,
                              location="Ann Arbor, 3rd floor window",
                              antenna="V3 dipole, 75 cm elements")

print(f"Scan complete. Found {len(result.found)} stations worth recording.")


