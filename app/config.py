import json
import os
from dataclasses import dataclass
from pathlib import Path
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]

def flag(key):
    value = os.getenv(key, 'false').lower()
    if value not in ('true','false'):
        raise ValueError(f'{key} must be true or false')
    return value == 'true'

def path(key, default):
    p = Path(os.getenv(key, default))
    return p if p.is_absolute() else ROOT / p

@dataclass(frozen=True)
class Settings:
    salon_id: str
    salon: dict
    backend: str
    live: bool
    phone: bool
    data_dir: Path
    booking_secret: str
    profile_path: Path
    executable: str
    api_key: str
    webhook_secret: str
    model: str
    voice: str
    transfer_number: str

    @classmethod
    def load(cls):
        load_dotenv(ROOT / '.env')
        sid = os.getenv('SALON_ID','magic-nails')
        salon = json.loads(path('SALONS_FILE','config/salons.example.json').read_text())[sid]
        backend = os.getenv('BOOKING_BACKEND','demo')
        live, phone = flag('LIVE_BOOKINGS'), flag('ENABLE_PHONE')
        secret = os.getenv('BOOKING_SECRET','')
        if backend not in ('demo','browser','callback','galaxy_request'):
            raise ValueError('Invalid BOOKING_BACKEND')
        if live and backend != 'browser':
            raise ValueError('Live bookings require browser backend')
        if phone and backend == 'demo':
            raise ValueError('Demo schedules may never be offered to real callers')
        if backend in ('browser','galaxy_request') or phone:
            if not salon.get('verified'):
                raise ValueError('Owner must verify salon config and set verified=true')
            if any(t.startswith('demo-') for t in salon['technicians']):
                raise ValueError('Remove all demo technicians')
            if len(secret) < 32:
                raise ValueError('Generate a stable BOOKING_SECRET (at least 32 characters)')
        if phone and not (os.getenv('OPENAI_API_KEY') and os.getenv('OPENAI_WEBHOOK_SECRET')):
            raise ValueError('Phone requires OpenAI API key and webhook secret')
        return cls(sid,salon,backend,live,phone,path('DATA_DIR','data'),secret or 'demo-only-secret-never-use-in-production',
                   path('BROWSER_PROFILE','config/galaxy.profile.example.json'),os.getenv('BROWSER_EXECUTABLE',''),
                   os.getenv('OPENAI_API_KEY',''),os.getenv('OPENAI_WEBHOOK_SECRET',''),os.getenv('OPENAI_MODEL','gpt-realtime-2.1'),
                   os.getenv('OPENAI_VOICE','marin'),os.getenv('TRANSFER_NUMBER',''))
