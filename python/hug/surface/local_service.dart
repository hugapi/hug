import 'dart:async';
import 'dart:convert';
import 'dart:io';

typedef LocalReply = ({int code, Object? data});

// One router lifecycle per running client. Do not put request data in
// arguments, environment variables, temporary files or a listening socket.
final localService = LocalService();

class LocalService {
  Process? _worker;
  StreamIterator<String>? _replies;
  bool _busy = false;

  void _discardReplies() {
    unawaited(_replies?.cancel());
    _replies = null;
  }

  Future<LocalReply> request(
    Uri endpoint, [
    Map<String, dynamic>? values,
  ]) async {
    if (!Platform.isLinux ||
        endpoint.scheme != 'hug-local' ||
        endpoint.hasAuthority ||
        endpoint.hasQuery ||
        endpoint.hasFragment ||
        !RegExp(r'^/api/[a-z][a-z0-9_-]*$').hasMatch(endpoint.path)) {
      throw const FormatException('Invalid local binding');
    }
    final post = values != null;
    final frame = utf8.encode(
      '${jsonEncode([post ? "POST" : "GET", endpoint.path, values])}\n',
    );
    if (frame.length > 262144) return (code: 400, data: null);
    // Never queue writes behind a timed-out or paused operation.
    if (_busy) return (code: post ? 409 : 503, data: null);
    _busy = true;
    var expired = false;
    Future<LocalReply> exchange() async {
      if (_worker == null) {
        final root = File(Platform.resolvedExecutable).parent.path;
        final env = Platform.environment;
        final worker = await Process.start(
          '$root/hug-service/runtime/bin/python',
          ['-IB', '$root/hug-service/worker.py'],
          workingDirectory: '$root/hug-service',
          includeParentEnvironment: false,
          environment: {
            for (final key in [
              'HOME',
              'XDG_DATA_HOME',
              'LANG',
              'LC_ALL',
              'TMPDIR',
            ])
              if (env[key] != null) key: env[key]!,
          },
        );
        unawaited(worker.stderr.drain<void>());
        unawaited(worker.stdin.done.then<void>((_) {}, onError: (Object _) {}));
        if (expired) {
          worker.kill(ProcessSignal.sigkill);
          throw const ProcessException('python', [], 'Service startup expired');
        }
        _worker = worker;
        _replies = StreamIterator(
          worker.stdout.transform(utf8.decoder).transform(const LineSplitter()),
        );
        unawaited(
          worker.exitCode.then((_) {
            if (identical(_worker, worker)) {
              _worker = null;
              if (!_busy) _discardReplies();
            }
          }),
        );
      }
      final worker = _worker!;
      final replies = _replies!;
      worker.stdin.add(frame);
      await worker.stdin.flush();
      if (!await replies.moveNext()) {
        throw const ProcessException('python', [], 'Service closed');
      }
      final result = jsonDecode(replies.current);
      if (result is! List || result.length != 2 || result.first is! int) {
        throw const FormatException('Invalid service response');
      }
      return (code: result.first as int, data: result.last);
    }

    try {
      return await exchange().timeout(Duration(seconds: post ? 15 : 4));
    } catch (_) {
      expired = true;
      _worker?.kill(ProcessSignal.sigkill);
      _worker = null;
      await _replies?.cancel();
      _replies = null;
      rethrow;
    } finally {
      _busy = false;
      if (_worker == null) _discardReplies();
    }
  }
}
