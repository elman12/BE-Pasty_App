# config.py
class Config:
    SQLALCHEMY_DATABASE_URI = 'mysql+pymysql://root:@localhost:3307/pasty_app_ta'
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SECRET_KEY = 'ini_secret_key_aman'
