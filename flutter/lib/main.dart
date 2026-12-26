import 'package:flutter/semantics.dart';
import 'package:material_ui/material_ui.dart';

import 'application.dart';
import 'pipe.dart' if (dart.library.js_interop) 'browser.dart' as bridge;

void main() {
  WidgetsFlutterBinding.ensureInitialized();
  // Retain semantics for the full window lifetime, including the first form.
  final semantics = SemanticsBinding.instance.ensureSemantics();
  AppLifecycleListener(onDetach: semantics.dispose);
  runApp(Application(request: bridge.request));
}
