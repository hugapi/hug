// Developer-owned main.dart. Add shared_preferences to the host pubspec.
import 'package:flutter/semantics.dart';
import 'package:hug_client/client.dart';
import 'package:material_ui/material_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  final handle = SemanticsBinding.instance.ensureSemantics();
  AppLifecycleListener(onDetach: handle.dispose);
  final reply = await request({'action': 'open'});
  final preferences = SharedPreferencesAsync();
  runApp(
    Shell(
      reply['root'],
      preferences,
      await preferences.getBool('dark') ?? false,
    ),
  );
}

class Shell extends StatefulWidget {
  const Shell(this.root, this.preferences, this.dark, {super.key});
  final Projection root;
  final SharedPreferencesAsync preferences;
  final bool dark;
  @override
  State<Shell> createState() => _ShellState();
}

class _ShellState extends State<Shell> {
  late bool dark = widget.dark;
  @override
  Widget build(BuildContext context) => MaterialApp(
    debugShowCheckedModeBanner: false,
    theme: dark ? ThemeData.dark() : ThemeData.light(),
    home: Builder(
      builder: (context) => Scaffold(
        appBar: AppBar(
          title: const Text('Control room'),
          actions: [
            IconButton(
              tooltip: 'Preferences',
              icon: const Icon(Icons.settings),
              onPressed: () => Navigator.of(context).push(
                MaterialPageRoute<void>(
                  builder: (context) => Scaffold(
                    appBar: AppBar(title: const Text('Preferences')),
                    body: SwitchListTile(
                      title: const Text('Dark console'),
                      value: dark,
                      onChanged: (value) async {
                        await widget.preferences.setBool('dark', value);
                        if (!mounted || !context.mounted) return;
                        setState(() => dark = value);
                        Navigator.of(context).pop();
                      },
                    ),
                  ),
                ),
              ),
            ),
          ],
        ),
        body: SafeArea(
          child: HugView(
            root: widget.root,
            request: request,
            factories: factories,
          ),
        ),
      ),
    ),
  );
}
