import 'dart:async';

import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:hug_studio_flutter/launch_actions.dart';
import 'package:hug_studio_flutter/projection.dart';
import 'package:material_ui/material_ui.dart';

const target = {'target': 4, 'revision': 'saved'};
const location = {'file': 'tools/parcel.py', 'line': 7, 'editor': 'Vim'};
const form = {'file': 'tools/parcel.py', 'name': 'postage', 'target': 4};
const approval = {'approval': 'once', 'trust': true};
final secret = 'af' * 32;
final link = 'http://127.0.0.1:50127/#$secret';

class Session {
  final calls = <Data>[];
  Data status = {'running': false};
  Data? review;
  Future<Data> Function(Data)? send;
  bool lost = false;

  List<String> get operations => calls.map((m) => m['op'] as String).toList();

  Future<Data> call(Data m) async {
    calls.add(m);
    if (send != null) return send!(m);
    switch (m['op']) {
      case 'location':
        return location;
      case 'jump':
        throw const FormatException('Reopen the changed source.');
      case 'runstatus':
        return status;
      case 'runreview':
      case 'adaptive_run_review':
      case 'libraryreview':
        review ??= {...form, 'kind': m['surface'], 'approval': 'once'};
        return review!;
      case 'run':
        final kind = review!['kind'];
        status = {
          ...form,
          'id': 'current',
          'kind': kind,
          'running': true,
          if (kind == 'flutter_web') 'url': link,
        };
        if (lost) throw StateError('Never show $secret');
        return status;
      case 'stop':
        expect(m, {'op': 'stop', 'id': 'current'});
        return status = {'running': false};
      default:
        throw StateError('Unexpected operation');
    }
  }
}

Future<void> mount(
  WidgetTester tester,
  Session session, {
  bool dirty = false,
  Widget? actions,
  double width = 840,
}) async {
  tester.view.devicePixelRatio = 1;
  tester.view.physicalSize = Size(width, 620);
  addTearDown(tester.view.resetDevicePixelRatio);
  addTearDown(tester.view.resetPhysicalSize);
  await tester.pumpWidget(
    MaterialApp(
      home: Scaffold(
        body:
            actions ??
            LaunchActions(
              call: session.call,
              target: 4,
              document: {...form, 'revision': 'saved'},
              dirty: dirty,
            ),
      ),
    ),
  );
  await tester.pumpAndSettle();
  expect(session.calls, isEmpty);
}

Future<void> tap(WidgetTester tester, String text) async {
  final control = find.text(text);
  await tester.ensureVisible(control);
  await tester.tap(control);
  await tester.pumpAndSettle();
}

Future<void> run(WidgetTester tester, String surface) async {
  await tap(tester, 'Run app');
  await tap(tester, surface);
}

void main() {
  testWidgets(
    'viewing source never jumps, stale refusal leaves location usable',
    (tester) async {
      final s = Session();
      await mount(tester, s, width: 320);
      await tester.tap(find.byTooltip('View Python location'));
      await tester.pumpAndSettle();
      expect(find.text('tools/parcel.py:7'), findsOneWidget);
      expect(s.calls, [
        {'op': 'location', ...target},
      ]);
      await tap(tester, 'Open in Vim');
      expect(find.text('Reopen the changed source.'), findsOneWidget);
      expect(find.text('Copy location'), findsOneWidget);
      expect(s.calls.last, {'op': 'jump', ...target});
      await tap(tester, 'Close');
    },
  );

  testWidgets('no configured editor leaves a copyable location only', (
    tester,
  ) async {
    final s = Session()..send = (m) async => {...location, 'editor': null};
    await mount(tester, s);
    await tester.tap(find.byTooltip('View Python location'));
    await tester.pumpAndSettle();
    expect(find.textContaining('HUG_DESIGNER_EDITOR'), findsOneWidget);
    expect(find.textContaining('Open in '), findsNothing);
    await tester.sendKeyEvent(LogicalKeyboardKey.escape);
    await tester.pumpAndSettle();
    expect(s.operations, ['location']);
  });

  testWidgets(
    'draft cannot start, Escape cancels desktop consent without an import',
    (tester) async {
      final dirty = Session();
      await mount(tester, dirty, dirty: true);
      await tap(tester, 'Run app');
      expect(find.textContaining('save your changes'), findsOneWidget);
      expect(find.text('Desktop'), findsNothing);
      await tap(tester, 'Close');
      expect(dirty.operations, ['runstatus']);

      final s = Session();
      await mount(tester, s);
      await run(tester, 'Desktop');
      expect(find.textContaining('package initializers'), findsOneWidget);
      expect(s.calls.last, {
        'op': 'runreview',
        ...target,
        'surface': 'flutter_native',
      });
      await tester.sendKeyEvent(LogicalKeyboardKey.escape);
      await tester.pumpAndSettle();
      expect(s.operations, ['runstatus', 'runreview']);
    },
  );

  testWidgets(
    'browser approval launches once, link stays private, stop uses the reviewed id',
    (tester) async {
      final s = Session();
      await mount(tester, s, width: 320);
      await run(tester, 'Browser');
      expect(s.calls.last, {
        'op': 'runreview',
        ...target,
        'surface': 'flutter_web',
      });
      await tap(tester, 'Trust and run');
      expect(s.calls.last, {'op': 'run', ...target, ...approval});
      expect(find.textContaining(secret), findsNothing);
      expect(find.text('Copy private link'), findsOneWidget);
      await tap(tester, 'Close');
      await tap(tester, 'Running app');
      await tap(tester, 'Stop app');
      expect(find.text('App stopped.'), findsOneWidget);
      expect(s.operations, [
        'runstatus',
        'runreview',
        'run',
        'runstatus',
        'stop',
      ]);
      await tap(tester, 'Close');
    },
  );

  testWidgets(
    'no mixed target, renderer or unverified desktop review can launch',
    (tester) async {
      for (final mismatch in [
        {'target': 9},
        {'file': 'different.py'},
        {'kind': 'native'},
        {'approval': ''},
      ]) {
        final s = Session()
          ..review = {
            ...form,
            'approval': 'once',
            'kind': 'flutter_native',
            ...mismatch,
          };
        await mount(tester, s);
        await run(tester, 'Desktop');
        expect(find.text('Trust and run'), findsNothing);
        await tap(tester, 'Close');
        expect(s.operations, ['runstatus', 'runreview']);
      }
    },
  );

  testWidgets(
    'lost startup reply offers status without replay and observes process exit',
    (tester) async {
      final s = Session()..lost = true;
      await mount(tester, s);
      await run(tester, 'Desktop');
      await tap(tester, 'Trust and run');
      expect(find.textContaining(secret), findsNothing);
      await tap(tester, 'Check status');
      expect(find.text('Stop app'), findsOneWidget);
      expect(find.text('Copy private link'), findsNothing);
      s.status = {'running': false};
      await tester.pump(const Duration(seconds: 3));
      await tester.pumpAndSettle();
      expect(find.text('App closed.'), findsOneWidget);
      expect(s.operations, [
        'runstatus',
        'runreview',
        'run',
        'runstatus',
        'runstatus',
      ]);
      await tap(tester, 'Close');
    },
  );

  testWidgets(
    'malformed address cannot be copied or opened and stale poll cannot undo stop',
    (tester) async {
      final s = Session()
        ..status = {
          ...form,
          'running': true,
          'kind': 'flutter_web',
          'id': 'current',
          'url': 'http://127.0.0.1:5000@other/#$secret',
        };
      await mount(tester, s);
      await tap(tester, 'Run app');
      expect(find.textContaining('could not be verified'), findsOneWidget);
      expect(find.text('Copy private link'), findsNothing);
      expect(find.text('Open app in browser'), findsNothing);
      final poll = Completer<Data>();
      s.send = (m) async =>
          m['op'] == 'runstatus' ? poll.future : {'running': false};
      await tester.pump(const Duration(seconds: 3));
      await tap(tester, 'Stop app');
      poll.complete(s.status);
      await tester.pumpAndSettle();
      expect(s.operations, ['runstatus', 'runstatus', 'stop']);
      expect(find.text('App stopped.'), findsOneWidget);
      await tap(tester, 'Close');
    },
  );
}
