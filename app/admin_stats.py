"""Statistiques privées SQLite, lues sans écriture sur une connexion courte."""

import json
import sqlite3
from collections import Counter
from contextlib import closing, contextmanager
from datetime import datetime, time, timedelta, timezone
from pathlib import Path

from app.config import withdrawn
from app.battle_archive import _is_ranked_battle
from app.battle_types import is_trophy_battle
from app.presentation import PARIS, as_dict, battle_mode

PAGE_SIZE = 50


@contextmanager
def snapshot(path: Path):
    with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True, timeout=1)) as db:
        db.row_factory = sqlite3.Row
        db.execute('BEGIN')
        yield db


def columns(db, table):
    return {row['name'] for row in db.execute(f'PRAGMA table_info({table})')}


def count(db, table):
    return db.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0] if columns(db, table) else 0


def days_ending_today(now, days):
    today = now.astimezone(PARIS).date()
    return [datetime.combine(today - timedelta(days=offset), time.min, tzinfo=PARIS)
            for offset in range(days - 1, -2, -1)]


def daily_counts(db, table, column, now, days=30):
    if column not in columns(db, table):
        return []
    first = db.execute(f'SELECT MIN({column}) FROM {table}').fetchone()[0]
    if first is None:
        return []
    bounds = days_ending_today(now, days)
    buckets = [(start.date().isoformat(), int(start.timestamp()), int(end.timestamp()))
               for start, end in zip(bounds, bounds[1:]) if first < end.timestamp()]
    if not buckets:
        return []
    values = ','.join('(?,?,?)' for _ in buckets)
    return [tuple(row) for row in db.execute(f'''
        WITH days(day, start, stop) AS (VALUES {values})
        SELECT day, (SELECT COUNT(*) FROM {table} WHERE {column} >= start AND {column} < stop
                     AND {column} <= ?)
        FROM days ORDER BY day
    ''', [value for bucket in buckets for value in bucket] + [int(now.timestamp())])]


def account_stats(db, now):
    account_columns = columns(db, 'brawliprout_accounts')
    verified = 'email_verified_at IS NOT NULL' if 'email_verified_at' in account_columns else '0'
    row = db.execute(f'''
        SELECT COUNT(*) AS total, COUNT(primary_tag) AS tracked,
               COALESCE(SUM({verified}), 0) AS verified
        FROM brawliprout_accounts
    ''').fetchone()
    daily = daily_counts(db, 'brawliprout_accounts', 'created_at', now)
    cumulative = []
    if daily:
        start = datetime.combine(datetime.fromisoformat(daily[0][0]).date(), time.min, tzinfo=PARIS)
        total = db.execute('SELECT COUNT(*) FROM brawliprout_accounts WHERE created_at < ?',
                           (int(start.timestamp()),)).fetchone()[0]
        for day, added in daily:
            total += added
            cumulative.append((day, total))
    session_columns = columns(db, 'brawliprout_sessions')
    active = None
    if 'last_activity_at' in session_columns:
        timestamp = int(now.timestamp())
        active = db.execute('''
            SELECT COUNT(DISTINCT CASE WHEN last_activity_at >= :now - 86400 THEN account_id END),
                   COUNT(DISTINCT CASE WHEN last_activity_at >= :now - 604800 THEN account_id END),
                   COUNT(DISTINCT CASE WHEN last_activity_at >= :now - 2592000 THEN account_id END)
            FROM brawliprout_sessions WHERE expires_at > :now AND last_activity_at <= :now
        ''', {'now': timestamp}).fetchone()
    return dict(row, daily=daily, cumulative=cumulative, active=tuple(active) if active is not None else None)


def archive_stats(db):
    if not columns(db, 'battles'):
        return {'total': 0, 'players': 0}
    return dict(db.execute('SELECT COUNT(*) AS total, COUNT(DISTINCT player_tag) AS players FROM battles').fetchone())


def read_overview(path, now):
    with snapshot(path) as db:
        accounts = account_stats(db, now)
        tags = dict(db.execute('''
            SELECT primary_tag, COUNT(*) FROM brawliprout_accounts
            WHERE primary_tag IS NOT NULL GROUP BY primary_tag
        '''))
        return {
            'growth': accounts,
            'tags': {tag: n for tag, n in tags.items() if not withdrawn(tag)},
            'archives': archive_stats(db),
            'archived_daily': daily_counts(db, 'battles', 'archived_at', now, days=1),
            'favorite_count': count(db, 'brawliprout_favorites'),
        }


def read_accounts(path, query, verification, tracking, order, page, now):
    with snapshot(path) as db:
        db.create_function('withdrawn', 1, withdrawn)
        db.create_function('casefold', 1, str.casefold, deterministic=True)
        fields = columns(db, 'brawliprout_accounts')
        email = 'a.email' if 'email' in fields else 'NULL'
        verified = 'a.email_verified_at IS NOT NULL' if 'email_verified_at' in fields else '0'
        created = 'a.created_at' if 'created_at' in fields else 'NULL'
        conditions, params = [], {'now': int(now.timestamp())}
        if query:
            conditions.append(f'''(instr(casefold(COALESCE({email}, '')), :query) > 0
                OR NOT withdrawn(a.primary_tag) AND instr(casefold(COALESCE(a.primary_name, '')), :query) > 0
                OR NOT withdrawn(a.primary_tag) AND instr(lower(COALESCE(a.primary_tag, '')), :query) > 0
                OR instr(lower(a.username), :query) > 0)''')
            params['query'] = query.casefold()
        if verification != 'all':
            conditions.append(f'({verified}) = :verified')
            params['verified'] = int(verification == 'yes')
        if tracking != 'all':
            conditions.append('(a.primary_tag IS NOT NULL) = :tracked')
            params['tracked'] = int(tracking == 'yes')
        where = 'WHERE ' + ' AND '.join(conditions) if conditions else ''
        total = db.execute(f'SELECT COUNT(*) FROM brawliprout_accounts a {where}', params).fetchone()[0]
        pages = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
        page = min(page, pages)
        sessions = columns(db, 'brawliprout_sessions')
        latest_activity = 'MAX(last_activity_at)' if 'last_activity_at' in sessions else 'NULL'
        latest_login = 'MAX(created_at)' if 'created_at' in sessions else 'NULL'
        join = f'''LEFT JOIN (
            SELECT account_id, {latest_activity} AS activity, {latest_login} AS login
            FROM brawliprout_sessions WHERE expires_at > :now GROUP BY account_id
        ) s ON s.account_id = a.id''' if sessions else 'LEFT JOIN (SELECT NULL AS account_id, NULL AS activity, NULL AS login) s ON 0'
        favorites = '''(SELECT COUNT(*) FROM brawliprout_favorites f WHERE f.account_id = a.id)''' if columns(db, 'brawliprout_favorites') else '0'
        order_by = 'activity' if order == 'activity' else 'registered_at'
        rows = db.execute(f'''
            SELECT a.id, a.username, {email} AS email, ({verified}) AS verified,
                   {created} AS registered_at, CASE WHEN NOT withdrawn(a.primary_tag) THEN a.primary_tag END AS primary_tag,
                   CASE WHEN NOT withdrawn(a.primary_tag) THEN a.primary_name END AS primary_name,
                   s.activity, s.login, {favorites} AS favorites
            FROM brawliprout_accounts a {join} {where}
            ORDER BY {order_by} DESC NULLS LAST, a.id ASC LIMIT :limit OFFSET :offset
        ''', dict(params, limit=PAGE_SIZE, offset=(page - 1) * PAGE_SIZE))
        return {'accounts': [dict(row) for row in rows], 'page': page, 'pages': pages, 'total': total}


def _classify_battle(payload):
    try:
        item = as_dict(json.loads(payload))
    except (ValueError, TypeError):
        return None
    if _is_ranked_battle(item):
        category = 'Classé'
    else:
        category = 'Trophées' if is_trophy_battle(item) else 'Autre ou indéterminé'
    mode = battle_mode(as_dict(item.get('battle')), as_dict(item.get('event')))
    return json.dumps((category, mode), ensure_ascii=False)


def read_data(path, now, days):
    with snapshot(path) as db:
        archive = archive_stats(db)
        daily = daily_counts(db, 'battles', 'archived_at', now)
        modes, categories = Counter(), Counter()
        if columns(db, 'battles'):
            db.create_function('classify_battle', 1, _classify_battle, deterministic=True)
            start = days_ending_today(now, days)[0].astimezone(timezone.utc).isoformat(timespec='microseconds')
            end = now.isoformat(timespec='microseconds')
            for label, total in db.execute('''
                SELECT classify_battle(payload) AS label, COUNT(*) FROM battles
                WHERE battle_time >= ? AND battle_time <= ?
                GROUP BY label ORDER BY COUNT(*) DESC, label
            ''', (start, end)):
                if label is not None:
                    category, mode = json.loads(label)
                    modes[mode] += total
                    categories[category] += total
        return {
            'archives': archive, 'archived_daily': daily,
            'modes': modes.most_common(), 'categories': categories.most_common(),
            'trophy_count': sum(count(db, table) for table in ('account_trophy_points', 'brawler_trophy_points',
                                                               'account_prestige_trophy_points_v2')),
            'account_count': count(db, 'brawliprout_accounts'),
        }


def database_sizes(path):
    sizes = {}
    for label, suffix in (('SQLite', ''), ('WAL', '-wal'), ('SHM', '-shm')):
        try:
            sizes[label] = path.with_name(path.name + suffix).stat().st_size
        except FileNotFoundError:
            sizes[label] = None if not suffix else 0
        except OSError:
            sizes[label] = None
    return sizes
