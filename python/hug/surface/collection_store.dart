import 'dart:convert';
import 'dart:io';

/// Another editor wrote a different snapshot after this view opened.
class CollectionChanged implements Exception {
  const CollectionChanged();
}

bool validTransaction(Object? row) {
  if (row is! Map || row.length != 2 || row['label'] is! String) return false;
  final cents = row['cents'];
  return cents is int &&
      cents >= -9007199254740991 &&
      cents <= 9007199254740991;
}

/// Keep the original list format readable by earlier native installations.
/// Reject unknown shapes before editing, so a damaged or newer document
/// cannot be silently rewritten with only the fields this runner knows.
List decodeCollection(String source, String kind) {
  final value = jsonDecode(source);
  if (value is! List ||
      (kind != 'board' && kind != 'register' && value.isEmpty)) {
    throw const FormatException('Invalid collection');
  }
  bool position(dynamic n) => n is num && n >= 0 && n <= 100;
  bool date(dynamic text) {
    if (text is! String || text.length != 10) return false;
    final when = DateTime.tryParse(text);
    return when != null &&
        when.year >= 1900 &&
        when.year <= 2200 &&
        when.toIso8601String().substring(0, 10) == text;
  }

  for (final entry in value) {
    if (kind == 'register' && validTransaction(entry)) continue;
    if (entry is! Map || entry['title'] is! String) {
      throw const FormatException('Invalid entry');
    }
    final valid = switch (kind) {
      'notebook' => entry.length == 2 && entry['body'] is String,
      'board' =>
        entry.length == 4 &&
            entry['detail'] is String &&
            position(entry['x']) &&
            position(entry['y']),
      'album' =>
        entry.length == 3 &&
            date(entry['date']) &&
            entry['photo'] is String &&
            RegExp(r'^[a-zA-Z0-9_-]+\.jpg$').hasMatch(entry['photo']),
      _ => false,
    };
    if (!valid) throw const FormatException('Invalid entry fields');
  }
  return value;
}

class CollectionStore {
  CollectionStore(this.file);
  final File file;
  String? _baseline;
  bool _opened = false;

  static void _regularOrAbsent(File target) {
    final kind = FileSystemEntity.typeSync(target.path, followLinks: false);
    if (kind != FileSystemEntityType.file &&
        kind != FileSystemEntityType.notFound) {
      throw const FileSystemException('Expected a regular file');
    }
  }

  String? _read() {
    _regularOrAbsent(file);
    try {
      return file.readAsStringSync();
    } on PathNotFoundException {
      return null;
    }
  }

  List open(String kind, List seed) {
    _opened = false;
    _baseline = _read();
    final items = decodeCollection(_baseline ?? jsonEncode(seed), kind);
    _opened = true;
    return items;
  }

  // POSIX advisory locks are per process. Queue same-isolate writes too.
  static final _writers = <String, Future<void>>{};

  /// Check before requesting a server effect. Release the lock before I/O
  /// on the network. The eventual commit must still compare the baseline.
  void checkWritable() {
    if (!_opened) throw StateError('Open a valid collection before editing');
    if (_writers.containsKey(file.absolute.path)) {
      throw const FileSystemException('Journal is busy');
    }
    final lockFile = File('${file.path}.lock');
    _regularOrAbsent(lockFile);
    final handle = lockFile.openSync(mode: FileMode.append);
    try {
      handle.lockSync(FileLock.exclusive);
      if (_read() != _baseline) throw const CollectionChanged();
    } finally {
      handle.closeSync();
    }
  }

  Future<void> commit(String next) async {
    if (!_opened) throw StateError('Open a valid collection before saving');
    final key = file.absolute.path;
    final before = _writers[key] ?? Future<void>.value();
    final write = before.then((_) => _replace(next));
    final done = write.catchError((Object _) {});
    _writers[key] = done;
    try {
      await write;
    } finally {
      if (identical(_writers[key], done)) _writers.remove(key);
    }
  }

  Future<void> _replace(String next) async {
    final lockFile = File('${file.path}.lock');
    _regularOrAbsent(lockFile);
    final handle = await lockFile.open(mode: FileMode.append);
    try {
      // Brief contention should lead to a fresh baseline check. Never
      // wait indefinitely for a different process to release its lock.
      for (var attempt = 0; ; attempt++) {
        try {
          await handle.lock(FileLock.exclusive);
          break;
        } on FileSystemException {
          if (attempt == 3) rethrow;
          await Future<void>.delayed(Duration(milliseconds: 25 << attempt));
        }
      }
      // An interrupted write must never truncate the last confirmed file.
      final scratch = await file.parent.createTemp('.hug-write-');
      try {
        final temporary = File('${scratch.path}/snapshot');
        await temporary.writeAsString(next, flush: true);
        if (_read() != _baseline) throw const CollectionChanged();
        await temporary.rename(file.path);
        _baseline = next;
      } finally {
        try {
          await scratch.delete(recursive: true);
        } on FileSystemException {
          // A cleanup failure does not undo a completed rename.
        }
      }
    } finally {
      await handle.close();
    }
  }
}
