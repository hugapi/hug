import 'package:material_ui/material_ui.dart';

import 'application.dart';
import 'controls.dart';
import 'loopback.dart';

void main() => runApp(
  MaterialApp(
    debugShowCheckedModeBanner: false,
    theme: hugTheme(Brightness.light),
    darkTheme: hugTheme(Brightness.dark),
    home: const Connect(),
  ),
);

/// No endpoint discovery, saved credentials or automatic connection.
class Connect extends StatefulWidget {
  const Connect({super.key});

  @override
  State<Connect> createState() => _ConnectState();
}

class _ConnectState extends State<Connect> {
  final _url = TextEditingController();
  Loopback? _session;
  String? _error;

  @override
  void dispose() {
    _url.dispose();
    super.dispose();
  }

  void _connect() {
    final session = Loopback.parse(_url.text.trim());
    if (session == null) {
      setState(() => _error = 'Use the full http://127.0.0.1 session link.');
      return;
    }
    _url.clear();
    setState(() {
      _error = null;
      _session = session;
    });
  }

  void _leave([String? error]) {
    setState(() {
      _session = null;
      _error = error;
    });
  }

  @override
  Widget build(BuildContext context) {
    final session = _session;
    if (session != null) {
      return _Connected(session: session, leave: _leave);
    }
    return Scaffold(
      body: SafeArea(
        child: Center(
          child: SingleChildScrollView(
            padding: const EdgeInsets.all(24),
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 480),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                spacing: 20,
                children: [
                  Text(
                    'Connect to a local app',
                    style: Theme.of(context).textTheme.headlineMedium,
                  ),
                  const Text(
                    'Use a trusted simulator session. Inputs and changes go to the computer running Python. History stays on the server.',
                  ),
                  TextField(
                    controller: _url,
                    obscureText: true,
                    autocorrect: false,
                    enableSuggestions: false,
                    decoration: InputDecoration(
                      labelText: 'Private session link',
                      errorText: _error,
                      errorMaxLines: 4,
                    ),
                  ),
                  FilledButton(
                    onPressed: _connect,
                    child: const Text('Connect'),
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}

class _Connected extends StatefulWidget {
  const _Connected({required this.session, required this.leave});
  final Loopback session;
  final void Function([String?]) leave;

  @override
  State<_Connected> createState() => _ConnectedState();
}

class _ConnectedState extends State<_Connected> {
  bool _disconnected = false;

  Future<Data> _request(Data message) async {
    try {
      final data = await widget.session.request(message);
      if (mounted && _disconnected) setState(() => _disconnected = false);
      return data;
    } on SessionEnded {
      if (mounted) widget.leave('Session rejected. Check the current link.');
      rethrow;
    } catch (_) {
      if (mounted) {
        if (message['action'] == 'open') {
          widget.leave('Could not connect. Check the server and session link.');
        } else {
          setState(() => _disconnected = true);
        }
      }
      rethrow;
    }
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    body: SafeArea(
      child: Column(
        children: [
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 16),
            child: Row(
              children: [
                Expanded(
                  child: Text(
                    _disconnected
                        ? 'Disconnected. Check the server.'
                        : 'Local port ${widget.session.port}',
                    semanticsLabel: _disconnected
                        ? 'Disconnected. Check the server.'
                        : null,
                  ),
                ),
                TextButton(
                  onPressed: () => widget.leave(),
                  child: const Text('Disconnect'),
                ),
              ],
            ),
          ),
          Expanded(
            child: ApplicationPage(request: _request, refreshOnResume: true),
          ),
        ],
      ),
    ),
  );
}
