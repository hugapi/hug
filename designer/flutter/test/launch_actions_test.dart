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
      case 'adaptive_run':
      case 'libraryrun':
        final kind = review!['kind'];
        status = {
          if (m['op'] == 'libraryrun') 'target': review!['target'] else ...form,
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
    'A contextual app stops from the primary button without leaking approval',
    (t) async {
      const focus = {'kind': 'action', 'name': 'quote'};
      const command = 'Run from action quote';
      const primary = ValueKey('primary');
      final session = Session();
      Data review(String approval, {bool contextual = false}) => {
        'kind': 'flutter_web',
        'approval': approval,
        'file': 'shop.py',
        'name': 'shop',
        'functions': ['quote'],
        if (contextual) 'focus': focus,
        'visual_revision': 'v1',
      };
      bool dirty = false;
      late StateSetter redraw;
      await mount(
        t,
        session,
        actions: LaunchStatus(
          child: StatefulBuilder(
            builder: (context, update) {
              redraw = update;
              return Wrap(
                children: [
                  for (final selected in [false, true])
                    LaunchActions.module(
                      key: selected ? const ValueKey('action') : primary,
                      call: session.call,
                      scope: 'shop.py',
                      functions: ['quote'],
                      visualRevision: 'v1',
                      focus: selected ? focus : null,
                      dirty: dirty,
                    ),
                ],
              );
            },
          ),
        ),
      );
      session.review = review('focused', contextual: true);
      await tap(t, command);
      await tap(t, 'Browser');
      expect(session.calls.last['focus'], focus);
      await tap(t, 'Trust and run');
      await tap(t, 'Close');
      expect(find.text(command), findsNothing);
      expect(find.text('Running app'), findsOneWidget);
      expect(
        find.descendant(
          of: find.byKey(primary),
          matching: find.text('Running app'),
        ),
        findsOneWidget,
      );
      redraw(() => dirty = true);
      await t.pumpAndSettle();
      await tap(t, 'Running app');
      expect(session.calls.last['op'], 'runstatus');
      expect(find.text('Trust and run'), findsNothing);
      await tap(t, 'Stop app');
      expect(find.textContaining('save your changes'), findsOneWidget);
      await tap(t, 'Close');
      expect(find.text('Running app'), findsNothing);
      expect(find.text(command), findsOneWidget);
      redraw(() => dirty = false);
      await t.pumpAndSettle();
      session.review = review('primary');
      await run(t, 'Browser');
      expect(session.calls.last['op'], 'adaptive_run_review');
      expect(session.calls.last.containsKey('focus'), isFalse);
      await tap(t, 'Trust and run');
      expect(session.calls.last, {
        'op': 'adaptive_run',
        'scope': 'shop.py',
        'approval': 'primary',
        'trust': true,
      });
      await tap(t, 'Close');
      // The child exited while the dialog was closed. Reopening asks again.
      session.status = {'running': false};
      await tap(t, 'Running app');
      expect(find.text('Trust and run'), findsNothing);
      expect(find.text('Stop app'), findsNothing);
      await tap(t, 'Close');
      expect(find.text(command), findsOneWidget);
      expect(find.text('Running app'), findsNothing);
      expect(
        session.operations.where((op) => op == 'adaptive_run'),
        hasLength(2),
      );
      expect(session.operations.where((op) => op == 'stop'), hasLength(1));
    },
  );

  testWidgets('Run from a field binds the saved location once', (tester) async {
    const focus = {'kind': 'field', 'name': 'quote', 'field': 'parcel.weight'};
    for (final reply in [
      null,
      {'kind': 'tool', 'name': 'quote'},
      focus,
    ]) {
      final session = Session()
        ..review = {
          'kind': 'flutter_web',
          'approval': 'once',
          'file': 'shop.py',
          'name': 'shop',
          'functions': ['quote'],
          'focus': reply,
          'visual_revision': 'v1',
        };
      await mount(
        tester,
        session,
        actions: LaunchActions.module(
          call: session.call,
          scope: 'shop.py',
          functions: ['quote'],
          visualRevision: 'v1',
          focus: focus,
        ),
      );
      await tap(tester, 'Run from field quote.parcel.weight');
      await tap(tester, 'Browser');
      expect(session.calls.last['focus'], focus);
      if (reply != focus) {
        expect(find.text('Trust and run'), findsNothing);
      } else {
        await tap(tester, 'Trust and run');
        expect(session.calls.last, {
          'op': 'adaptive_run',
          'scope': 'shop.py',
          ...approval,
        });
        await tap(tester, 'Stop app');
      }
      await tap(tester, 'Close');
    }
  });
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

  testWidgets(
    'review binds every visible module tool and the exact nested scope',
    (tester) async {
      const review = {
        'kind': 'flutter_web',
        'approval': 'once',
        'file': 'shop/pricing.py',
        'name': 'shop.pricing',
        'functions': ['quote', 'discount'],
        'route': '/',
      };
      for (final mismatch in <Data>[
        {
          'functions': ['quote', 'hidden'],
        },
        {
          'functions': ['quote', 'quote'],
        },
        {'name': 'pricing'},
        {'file': 'pricing.py'},
        {},
      ]) {
        final s = Session()..review = {...review, ...mismatch};
        await mount(
          tester,
          s,
          actions: LaunchActions.module(
            call: s.call,
            scope: 'shop/pricing.py',
            functions: const ['discount', 'quote'],
          ),
        );
        await run(tester, 'Browser');
        expect(s.calls.last, {
          'op': 'adaptive_run_review',
          'scope': 'shop/pricing.py',
          'surface': 'flutter_web',
        });
        if (mismatch.isNotEmpty) {
          expect(find.text('Trust and run'), findsNothing);
          await tap(tester, 'Close');
          continue;
        }
        expect(find.text('Opens quote, discount.'), findsOneWidget);
        expect(
          find.bySemanticsLabel(
            RegExp(r'shop/pricing\.py\s+/\s+shop\.pricing'),
          ),
          findsOneWidget,
        );
        expect(find.text('Page /'), findsNothing);
        await tap(tester, 'Trust and run');
        expect(s.calls.last, {
          'op': 'adaptive_run',
          'scope': 'shop/pricing.py',
          ...approval,
        });
        await tap(tester, 'Stop app');
        await tap(tester, 'Close');
      }
    },
  );

  testWidgets(
    'library origin, source and scalar choices stay bound to the approval',
    (tester) async {
      const types = {'weight': 'float'};
      const review = {
        'kind': 'flutter_native',
        'approval': 'once',
        'target': 'parcel.price',
        'origin': 'parcel.rates.quote',
        'types': types,
        'review': 'Imports this library.',
        'source': 'project',
      };
      for (final mismatch in <Data>[
        {'origin': 'another.quote'},
        {'source': 'installed'},
        {
          'types': {'weight': 'str'},
        },
        {'target': 'parcel.rates.quote'},
        {},
      ]) {
        final s = Session()..review = {...review, ...mismatch};
        await mount(
          tester,
          s,
          width: 330,
          actions: LaunchActions.library(
            call: s.call,
            module: 'parcel',
            name: 'price',
            revision: 'current',
            origin: 'parcel.rates.quote',
            source: 'project',
            types: types,
          ),
        );
        await run(tester, 'Desktop');
        expect(s.calls.last, {
          'op': 'libraryreview',
          'surface': 'flutter_native',
          'module': 'parcel',
          'name': 'price',
          'types': types,
          'revision': 'current',
        });
        if (mismatch.isNotEmpty) {
          expect(find.text('Trust and run'), findsNothing);
          await tap(tester, 'Close');
          continue;
        }
        expect(
          find.text('Defined by parcel.rates.quote (project)'),
          findsOneWidget,
        );
        expect(find.text('weight as float'), findsOneWidget);
        await tap(tester, 'Trust and run');
        expect(s.calls.last, {'op': 'libraryrun', ...approval});
        await tap(tester, 'Stop app');
        await tap(tester, 'Close');
      }
    },
  );

  testWidgets(
    'status without a selection can stop an existing app, never start one',
    (tester) async {
      final s = Session()
        ..status = {
          'running': true,
          'id': 'current',
          'target': 'parcel.price',
          'kind': 'flutter_native',
        };
      await mount(tester, s, actions: LaunchActions.status(call: s.call));
      await tap(tester, 'App status');
      expect(find.text('parcel.price'), findsOneWidget);
      await tap(tester, 'Stop app');
      expect(find.text('Desktop'), findsNothing);
      expect(find.text('Browser'), findsNothing);
      expect(s.operations, ['runstatus', 'stop']);
      await tap(tester, 'Close');
    },
  );
}
