"""Rebuild verified download state from a digest-specific partial file."""
import hashlib


def resume_state(path, parts, cancelled=lambda: False):
    total = hashlib.sha256()
    start = 0
    with path.open('rb') as stream:
        length = path.stat().st_size
        for index, part in enumerate(parts):
            before = total.copy()
            digest = hashlib.sha256()
            count = 0
            # Unknown-length responses cannot be resumed safely.
            available = min(part.size, max(0, length - start)) if part.size else 0
            while count < available:
                if cancelled():
                    raise InterruptedError('Download resume cancelled')
                data = stream.read(min(1024 * 1024, available - count))
                if not data:
                    break
                digest.update(data)
                total.update(data)
                count += len(data)
            complete = bool(part.size and count == part.size)
            if complete and part.digest and digest.hexdigest() != part.digest[7:].lower():
                total, digest, count, complete = before.copy(), hashlib.sha256(), 0, False
            state = dict(index=index, start=start, before=before, digest=digest,
                         count=count, total=total, complete=complete)
            if not complete:
                return state
            start += count
    return state
