import sys
import os

# Tambahkan path ke folder Flask-mu
sys.path.insert(0, os.path.dirname(__file__))

from app import app as application
