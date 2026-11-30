"""Private operator CLI. Never publish its output. Review Galaxy before reconciliation."""
import argparse,json
from app.config import Settings
from app.store import Store

def main():
    p=argparse.ArgumentParser(); sub=p.add_subparsers(dest='action',required=True)
    sub.add_parser('callbacks'); sub.add_parser('unknown'); sub.add_parser('requests'); sub.add_parser('accuracy')
    q=sub.add_parser('resolve-request'); q.add_argument('fingerprint')
    qg=q.add_mutually_exclusive_group(required=True); qg.add_argument('--entered-in-galaxy',action='store_true'); qg.add_argument('--declined',action='store_true')
    q.add_argument('--reference'); q.add_argument('--reason', choices=Store.REQUEST_REASONS)
    c=sub.add_parser('resolve-callback'); c.add_argument('id',type=int)
    a=sub.add_parser('resolve-attempt'); a.add_argument('fingerprint'); a.add_argument('--verified-in-galaxy',action='store_true',required=True)
    g=a.add_mutually_exclusive_group(required=True);g.add_argument('--reference');g.add_argument('--no-booking-found',action='store_true')
    args=p.parse_args(); s=Settings.load(); db=Store(s.data_dir/'reception.sqlite3')
    if args.action=='callbacks': print(json.dumps(db.pending_callbacks(),indent=2))
    elif args.action=='unknown': print(json.dumps(db.unresolved_attempts(),indent=2))
    elif args.action=='requests': print(json.dumps(db.open_requests(),indent=2))
    elif args.action=='accuracy': print(json.dumps(db.accuracy_report(),indent=2))
    elif args.action=='resolve-request':
        ok=db.resolve_request(args.fingerprint,'entered' if args.entered_in_galaxy else 'declined',args.reference,args.reason)
        print('Updated' if ok else 'Not found')
    elif args.action=='resolve-callback': print('Resolved' if db.resolve_callback(args.id) else 'Not found')
    else: print('Reconciled' if db.resolve_attempt(args.fingerprint,args.reference) else 'Not found')
if __name__=='__main__': main()
