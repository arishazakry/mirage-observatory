#=================================================================
#
#
# This program tunes to an FM frequency (WBFM) using the RTL-FM
#
# Author: Dogan Ibrahim (G7SCU)
# File: simpleFM.py
# Date: February 2024

# Manual tuning  
#=================================================================
import os
print("")
print("SimpleFM - Tune to a FM frequency")
print("==================================================================")
print("")

freq = 1000*float(input("Enter the FM frequency (kHz): "))
frequency = str(freq)
rtl = "rtl_fm - M wbfm -f" + frequency + " | aplay -r 32000 -fS16_LE -c 1"
os.system(rtl)