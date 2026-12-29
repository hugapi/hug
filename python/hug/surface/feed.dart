import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:material_ui/material_ui.dart';

import 'local_service.dart';

/// Only the two public numeric fields are retained.
typedef Reading = ({double value, int? cpus});

class FeedStopped implements Exception {
  const FeedStopped(this.reason, {this.retryable = true});
  final bool retryable;
  final String reason;
}

Reading decodeReading(String raw) {
  final message = jsonDecode(raw);
  if (message is! Map) throw const FormatException();
  final value = message['value'];
  final cpus = message['cpus'];
  if (value is! num ||
      !value.isFinite ||
      (cpus != null && (cpus is! int || cpus < 1 || cpus > 9007199254740991))) {
    throw const FormatException();
  }
  return (value: value.toDouble(), cpus: cpus as int?);
}

// Keep local test traffic on loopback even on hosts with a system proxy.
void configureClient(HttpClient client, Uri endpoint) {
  client.autoUncompress = false;
  if (endpoint.host == 'localhost' ||
      InternetAddress.tryParse(endpoint.host)?.isLoopback == true) {
    client.findProxy = (_) => 'DIRECT';
  }
}

void _checkStatus(int code) {
  if (code >= 500) throw const HttpException('Service unavailable');
  if (code == 401 || code == 403) throw const FeedStopped('Access denied');
  if (code == 429) throw const FeedStopped('Rate limited');
  if (code != 200) throw const FeedStopped('Check endpoint');
}

/// One GET with no redirects, cookie jar reuse or persistent connection.
Future<Reading> fetchReading(Uri endpoint, HttpClient client) async {
  if (endpoint.scheme == 'hug-local') {
    final reply = await localService.request(endpoint);
    if (reply.code == 0) {
      throw const FeedStopped(
        'Local service failed to start. Reopen the app.',
        retryable: false,
      );
    }
    _checkStatus(reply.code);
    return decodeReading(jsonEncode(reply.data));
  }
  configureClient(client, endpoint);
  final request = await client.getUrl(endpoint);
  request.followRedirects = false;
  request.headers.set(HttpHeaders.acceptEncodingHeader, 'identity');
  request.persistentConnection = false;
  request.headers.set(HttpHeaders.acceptHeader, 'application/json');
  request.headers.set(HttpHeaders.cacheControlHeader, 'no-store');
  final response = await request.close();
  final code = response.statusCode;
  _checkStatus(code);
  if (response.headers.contentType?.mimeType != 'application/json') {
    throw const FormatException();
  }
  final bytes = <int>[];
  await for (final chunk in response) {
    if (bytes.length + chunk.length > 16384) throw const FormatException();
    bytes.addAll(chunk);
  }
  return decodeReading(utf8.decode(bytes));
}

double feedCeiling(List<double> values) {
  double top = 5;
  for (final sample in values) {
    while (sample > top) {
      top = top > double.maxFinite / 2 ? sample : top * 2;
    }
  }
  return top;
}

class LiveFeed extends StatefulWidget {
  const LiveFeed(
    this.endpoint,
    this.unit, {
    super.key,
    required this.accent,
    this.adaptive = false,
    this.read = fetchReading,
  });
  final Uri endpoint;
  final String unit;
  final Color accent;
  final bool adaptive;
  final Future<Reading> Function(Uri, HttpClient) read;

  @override
  State<LiveFeed> createState() => _LiveFeedState();
}

class _LiveFeedState extends State<LiveFeed> with WidgetsBindingObserver {
  final values = <double>[];
  int? cpus;
  Timer? timer;
  HttpClient? active;
  int delay = 1, generation = 0;
  bool paused = false, hidden = false;
  String? stopped;
  bool retryable = true;
  String status = 'Connecting…';
  String updated = '';
  bool get enabled => !hidden && !paused && stopped == null;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    hidden = background(WidgetsBinding.instance.lifecycleState);
    if (enabled) poll();
  }

  bool background(AppLifecycleState? state) =>
      state == AppLifecycleState.paused ||
      state == AppLifecycleState.hidden ||
      state == AppLifecycleState.detached;

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    final next = background(state);
    if (next == hidden) return;
    hidden = next;
    restart();
  }

  void cancel() {
    generation++;
    timer?.cancel();
    active?.close(force: true);
    active = null;
  }

  void restart() {
    cancel();
    setState(() {
      delay = 1;
      status = stopped ?? (paused || hidden ? 'Paused' : 'Connecting…');
    });
    if (enabled) poll();
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    cancel();
    super.dispose();
  }

  Future<void> poll() async {
    final ticket = generation;
    final client = HttpClient()..connectionTimeout = const Duration(seconds: 4);
    active = client;
    try {
      final reading = await widget
          .read(widget.endpoint, client)
          .timeout(const Duration(seconds: 4));
      if (ticket != generation) return;
      values.add(reading.value);
      if (values.length > 60) values.removeAt(0);
      cpus = reading.cpus;
      updated = DateTime.now().toIso8601String().substring(11, 19);
      status = 'Live';
      delay = 1;
    } on Exception catch (error) {
      if (ticket != generation) return;
      retryable = error is! FeedStopped || error.retryable;
      stopped = switch (error) {
        FeedStopped() => error.reason,
        FormatException() => 'Invalid sample',
        HandshakeException(message: 'Connection terminated during handshake') =>
          null,
        HandshakeException() => 'Check connection security',
        _ => null,
      };
      status = stopped ?? 'Reconnecting…';
      delay = (delay * 2).clamp(1, 8);
    } finally {
      client.close(force: true);
      if (identical(active, client)) active = null;
    }
    setState(() {});
    if (enabled) timer = Timer(Duration(seconds: delay), poll);
  }

  @override
  Widget build(BuildContext context) {
    final ink = Theme.of(context).colorScheme.onSurface;
    final accent = widget.accent;
    final live = status == 'Live';
    final top = widget.adaptive ? feedCeiling(values) : 100.0;
    final ceiling = top.toStringAsFixed(0);
    final line = ink.withValues(alpha: .22);
    const mono = TextStyle(fontFamily: 'monospace');
    final latest = values.isEmpty ? '—' : values.last.toStringAsFixed(2);
    final range = values.isEmpty
        ? 'No samples'
        : 'Low ${values.reduce((a, b) => a < b ? a : b).toStringAsFixed(2)}   High ${values.reduce((a, b) => a > b ? a : b).toStringAsFixed(2)}';
    return Container(
      padding: const EdgeInsets.all(18),
      decoration: BoxDecoration(
        border: Border.all(color: line),
        borderRadius: BorderRadius.circular(12),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        spacing: 16,
        children: [
          Wrap(
            alignment: WrapAlignment.spaceBetween,
            crossAxisAlignment: WrapCrossAlignment.center,
            spacing: 12,
            children: [
              Semantics(
                liveRegion: true,
                child: Text(
                  status,
                  style: mono.copyWith(
                    color: live ? accent : ink,
                    fontSize: 19,
                    fontWeight: FontWeight.bold,
                  ),
                ),
              ),
              if (retryable)
                OutlinedButton.icon(
                  onPressed: () {
                    if (stopped != null) {
                      stopped = null;
                    } else {
                      paused = !paused;
                    }
                    restart();
                  },
                  icon: Icon(enabled ? Icons.pause : Icons.play_arrow),
                  label: Text(
                    stopped != null
                        ? 'Try again'
                        : paused
                        ? 'Resume'
                        : 'Pause',
                  ),
                ),
            ],
          ),
          Wrap(
            crossAxisAlignment: WrapCrossAlignment.center,
            spacing: 16,
            children: [
              Text(
                live ? latest : '—',
                style: mono.copyWith(
                  fontWeight: FontWeight.bold,
                  fontSize: 56,
                  color: accent,
                ),
              ),
              Text(widget.unit, style: mono.copyWith(fontSize: 16)),
            ],
          ),
          Semantics(
            image: true,
            label: 'Recent samples. $range. Scale 0 to $ceiling.',
            child: SizedBox(
              height: MediaQuery.sizeOf(context).height.clamp(480, 960) * .21,
              child: CustomPaint(
                painter: _Bars(List.of(values), accent, line, top),
              ),
            ),
          ),
          Wrap(
            alignment: WrapAlignment.spaceBetween,
            spacing: 16,
            runSpacing: 10,
            children: [
              Text('Scale 0–$ceiling', style: mono),
              Text(range, style: mono),
              Text('${values.length} / 60 samples', style: mono),
            ],
          ),
          Divider(color: line, height: 1),
          Wrap(
            alignment: WrapAlignment.spaceBetween,
            spacing: 16,
            runSpacing: 10,
            children: [
              if (cpus != null) Text('$cpus logical CPUs', style: mono),
              if (updated.isNotEmpty) Text('Last sample $updated', style: mono),
            ],
          ),
        ],
      ),
    );
  }
}

class _Bars extends CustomPainter {
  const _Bars(this.data, this.accent, this.line, this.top);
  final double top;
  final List<double> data;
  final Color accent, line;
  @override
  void paint(Canvas canvas, Size size) {
    final paint = Paint()..color = line;
    for (var i = 0; i <= 4; i++) {
      final y = i * size.height / 4;
      canvas.drawLine(Offset(0, y), Offset(size.width, y), paint);
    }
    final step = size.width / 60;
    for (var i = 0; i < data.length; i++) {
      final x = size.width - step * (data.length - i);
      final h = (data[i] / top * size.height).clamp(2.0, size.height);
      paint.color = i == data.length - 1
          ? accent
          : accent.withValues(alpha: .70);
      canvas.drawRect(
        Rect.fromLTWH(x + step * .15, size.height - h, step * .7, h),
        paint,
      );
    }
  }

  @override
  bool shouldRepaint(_Bars old) => true;
}
