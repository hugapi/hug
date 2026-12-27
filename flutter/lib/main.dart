import 'dart:async' show scheduleMicrotask;

import 'package:flutter/foundation.dart' show kIsWeb;
import 'package:flutter/scheduler.dart' show SchedulerPhase;
import 'package:flutter/semantics.dart';
import 'package:material_ui/material_ui.dart';

import 'application.dart';
import 'pipe.dart' if (dart.library.js_interop) 'browser.dart' as bridge;

void main() {
  WidgetsFlutterBinding.ensureInitialized();
  // Retain semantics for the full window lifetime, including the first form.
  final semantics = SemanticsBinding.instance.ensureSemantics();
  if (kIsWeb) FocusManager.instance.addListener(_attachWebEditor);
  AppLifecycleListener(
    onDetach: () {
      if (kIsWeb) FocusManager.instance.removeListener(_attachWebEditor);
      semantics.dispose();
    },
  );
  runApp(Application(request: bridge.request));
}

// Browser focus arrives before Flutter attaches its editing client in the
// next semantics frame. An immediate keystroke can otherwise be overwritten
// by the initial value. Expedite that frame without handling the text here.
void _attachWebEditor() {
  final node = FocusManager.instance.primaryFocus;
  if (node == null) return;
  // Let focus notifications finish. Waiting for a timer or the next vsync
  // can put this work behind the browser's first input event.
  scheduleMicrotask(() {
    final binding = WidgetsBinding.instance;
    if (binding.lifecycleState != AppLifecycleState.resumed ||
        binding.schedulerPhase != SchedulerPhase.idle ||
        !binding.hasScheduledFrame ||
        !node.hasPrimaryFocus) {
      return;
    }
    final context = node.context;
    if (context == null || !context.mounted) return;
    final editor = context.findAncestorWidgetOfExactType<EditableText>();
    if (editor == null || editor.focusNode != node || editor.readOnly) return;

    // Match web's uninterrupted begin/draw pair. A null timestamp keeps
    // animation time unchanged. Never leave an open frame on blur or close.
    try {
      binding.handleBeginFrame(null);
    } finally {
      if (binding.schedulerPhase == SchedulerPhase.midFrameMicrotasks) {
        binding.handleDrawFrame();
      }
    }
  });
}
