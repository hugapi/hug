import 'package:material_ui/material_ui.dart' show TextField;
import 'package:flutter_test/flutter_test.dart';
import 'package:hug_studio_flutter/launch_actions.dart';
import 'package:hug_studio_flutter/projection.dart';

import 'launch_actions_test.dart' show Session, mount, tap;

const actor = {'name': 'identify', 'path': 'policy.py', 'line': 9};
const focus = {
  'kind': 'form',
  'target': 'record',
  'binding': 'draft',
  'key': 'entry',
  'section': null,
};
const context = {
  'actor': actor,
  'focus': focus,
  'revision': 'revision',
  'opaque': false,
};
const review = {
  'name': 'home',
  'file': 'tools/events.py',
  'target': 4,
  'kind': 'flutter_web',
  'approval': 'once',
  'sign_in': true,
  'focus_node': '0.0',
  'route': '/work',
  'page_context': context,
};

Future<Session> check(
  WidgetTester t,
  Data change, {
  String part = '',
  bool guarded = true,
  bool receives = true,
}) async {
  final s = Session()..review = {...review, ...change};
  await mount(
    t,
    s,
    actions: LaunchActions(
      call: s.call,
      target: 4,
      focusNode: '0.0$part',
      document: {
        'name': 'home',
        'file': 'tools/events.py',
        'revision': 'revision',
        if (guarded) 'actor': actor,
        if (guarded)
          'controls': [
            {
              'target': 'record',
              'path': 'actions.py',
              'receives_actor': receives,
              'node': [0],
            },
            {
              'target': 'unrelated',
              'path': 'admin.py',
              'receives_actor': false,
              'node': [1],
            },
          ],
        'page': {
          'route': '/work',
          'root': {
            'kind': 'column',
            'children': [
              {
                'kind': 'form',
                'target': 'record',
                'fields': ['task.note'],
                'binding': 'draft',
                'properties': {
                  'key': {'value': 'entry'},
                },
              },
              if (!guarded)
                {
                  'kind': 'row',
                  'children': [
                    {'kind': 'opaque'},
                  ],
                },
            ],
          },
        },
      },
    ),
  );
  await tap(
    t,
    'Run from component 0.0${part.isEmpty ? '' : ' · ${part.substring(1).replaceAll('/', ' ')}'}',
  );
  await tap(t, 'Browser');
  expect(s.operations, ['runstatus', 'runreview']);
  return s;
}

void main() {
  for (final state in ['public', 'guarded', 'stale']) {
    testWidgets('Terminal review for a $state page', (t) async {
      final session = Session()
        ..review = {
          ...review,
          'kind': 'terminal',
          'focus_node': null,
          'sign_in': false,
          'page_context': {
            ...context,
            'actor': null,
            'focus': null,
            'revision': state == 'stale' ? 'other' : 'revision',
          },
        };
      await mount(
        t,
        session,
        actions: LaunchActions(
          call: session.call,
          target: 4,
          document: {
            'name': 'home',
            'file': 'tools/events.py',
            'revision': 'revision',
            if (state == 'guarded') 'actor': actor,
            'page': {
              'route': '/work',
              'root': {'kind': 'heading'},
            },
          },
        ),
      );
      await tap(t, 'Run app');
      if (state == 'guarded') {
        expect(find.text('Terminal'), findsNothing);
        return;
      }
      await tap(t, 'Terminal');
      expect(session.operations, ['runstatus', 'runreview']);
      expect(session.calls.last['surface'], 'terminal');
      expect(
        find.text('Trust and run'),
        state == 'stale' ? findsNothing : findsOneWidget,
      );
      if (state == 'public') {
        await tap(t, 'Trust and run');
        expect(session.operations.last, 'run');
        expect(find.text('Stop app'), findsOneWidget);
        await tap(t, 'Stop app');
        expect(session.operations.last, 'stop');
      }
    });
  }

  for (final route in ['/books/7', '/books/9']) {
    testWidgets('verify one numeric page review $route', (t) async {
      const template = '/books/{book_id}';
      final s = Session()
        ..review = {
          ...review,
          'focus_node': null,
          'sign_in': false,
          'route': route,
          'page_parameter': 'book_id',
          'page_template': template,
          'page_param': '7',
          'page_context': {...context, 'focus': null, 'actor': null},
        };
      await mount(
        t,
        s,
        actions: LaunchActions(
          call: s.call,
          target: 4,
          document: {
            'name': 'home',
            'file': 'tools/events.py',
            'revision': 'revision',
            'page_parameter': 'book_id',
            'page': {
              'route': template,
              'root': {'kind': 'heading'},
            },
          },
        ),
      );
      await tap(t, 'Run app');
      for (final value in ['00', '2147483648', '-1', '7']) {
        await t.enterText(find.byType(TextField), value);
        await t.pumpAndSettle();
        await tap(t, 'Browser');
        if (value != '7') expect(s.operations, ['runstatus']);
      }
      expect(s.calls.last['page_param'], '7');
      expect(
        find.text('Trust and run'),
        route == '/books/7' ? findsOneWidget : findsNothing,
      );
      if (route == '/books/7') {
        expect(find.text('Page /books/7'), findsOneWidget);
        await tap(t, 'Cancel');
        await tap(t, 'Run app');
        expect(find.text('7'), findsNothing);
      }
    });
  }
  for (final leaf in ['field/task.note', 'action', 'result']) {
    testWidgets('Review $leaf at the verified guarded placement only', (
      t,
    ) async {
      final selected = {
        ...focus,
        'part': leaf.split('/').first,
        if (leaf.startsWith('field')) 'field': 'task.note',
      };
      for (final valid in [false, true]) {
        final session = await check(t, {
          'focus_node': '0.0/$leaf',
          'page_context': {...context, 'focus': valid ? selected : focus},
        }, part: '/$leaf');
        expect(
          find.text('Trust and run'),
          valid ? findsOneWidget : findsNothing,
        );
        if (valid)
          expect(
            find.textContaining('actions.py · receives identity'),
            findsOneWidget,
          );
        await tap(t, valid ? 'Cancel' : 'Close');
        expect(session.operations, ['runstatus', 'runreview']);
      }
    });
  }

  for (final receives in [true, false]) {
    testWidgets(
      'Inspect saved provider and selected control with receives_actor=$receives',
      (t) async {
        final session = await check(t, {}, receives: receives);
        expect(
          find.textContaining('Provider identify in policy.py at line 9'),
          findsOneWidget,
        );
        expect(
          find.textContaining(
            receives ? 'receives identity' : 'no identity parameter',
          ),
          findsOneWidget,
        );
        expect(find.textContaining('unrelated'), findsNothing);
        expect(
          find.textContaining('form · record · binding draft · key entry'),
          findsOneWidget,
        );
        expect(find.text('Page /work'), findsOneWidget);
        await tap(t, 'Trust and run');
        expect(session.calls.last, {
          'op': 'run',
          'target': 4,
          'revision': 'revision',
          'approval': 'once',
          'trust': true,
        });
        await tap(t, 'Close');
      },
    );
  }
  testWidgets('Warn before opening a saved page with unverified siblings', (
    t,
  ) async {
    await check(t, {
      'sign_in': false,
      'page_context': {...context, 'actor': null, 'opaque': true},
    }, guarded: false);
    expect(find.textContaining('cannot inspect'), findsOneWidget);
    expect(find.textContaining('No identity provider'), findsOneWidget);
    expect(find.text('Trust and run'), findsOneWidget);
    await tap(t, 'Cancel');
  });

  testWidgets(
    'No approval for a different page, guard, placement or opaque state',
    (t) async {
      for (final change in <Data>[
        {'route': '/other'},
        {'file': 'other/events.py'},
        {'sign_in': false},
        {'page_context': null},
        for (final replacement in <Data>[
          {'actor': null},
          {
            'actor': {...actor, 'path': 'other.py'},
          },
          {
            'actor': {...actor, 'line': 10},
          },
          {'opaque': true},
          {'revision': 'stale'},
          {'focus': null},
          {
            'focus': {...focus, 'binding': 'other'},
          },
          {
            'focus': {...focus, 'target': 'reassigned'},
          },
          {
            'focus': {...focus, 'key': 'other'},
          },
        ])
          {
            'page_context': {...context, ...replacement},
          },
      ]) {
        final session = await check(t, change);
        expect(
          find.text('Trust and run'),
          findsNothing,
          reason: change.toString(),
        );
        await tap(t, 'Close');
        expect(session.operations, ['runstatus', 'runreview']);
      }
    },
  );
}
