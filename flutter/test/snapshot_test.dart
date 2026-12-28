import 'dart:async';

import 'package:flutter_test/flutter_test.dart';
import 'package:hug_flutter/application.dart';
import 'package:hug_flutter/controls.dart';
import 'package:material_ui/material_ui.dart';

const _writer = {
  'id': 'write',
  'kind': 'form',
  'title': 'New',
  'button': 'Save',
  'fields': [],
};
const _reader = {
  'id': 'recent',
  'kind': 'table',
  'automatic': true,
  'title': 'Recent',
  'refresh': 'write',
  'snapshot_source': true,
  'columns': ['Title', 'Amount', 'Other'],
  'field_names': ['title', 'amount', 'other'],
  'presentation': {
    'shared': {
      'kind': 'table',
      'fields': ['title', 'amount'],
      'search': true,
      'decimals': {'amount': 2},
    },
    'narrow': {
      'fields': ['title'],
      'decimals': {},
    },
  },
};
const _snapshot = {
  'id': 'alternate',
  'kind': 'snapshot',
  'source': 'recent',
  'title': 'Recent',
  'view': 'cards',
};
const _root = {
  'kind': 'column',
  'children': [_writer, _snapshot, _reader],
};
Data _page(String title) => {
  'rows': [
    [title, '1.005', 'hidden'],
  ],
  'next': 'cursor',
};

Future<void> _press(WidgetTester tester, String name) async {
  final target = find.text(name);
  await tester.ensureVisible(target);
  await tester.pumpAndSettle();
  await tester.tap(target);
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('one loaded page, one search, one refresh, no reads on resize', (
    tester,
  ) async {
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final calls = <String>[];
    await tester.pumpWidget(
      Application(
        request: (message) async {
          calls.add(message['action']);
          return switch (message['action']) {
            'open' => {'root': _root},
            'submit' => {'result': 'saved'},
            'read' => _page(calls.contains('submit') ? 'Green' : 'Blue'),
            _ => throw StateError('Unexpected call'),
          };
        },
      ),
    );
    for (final width in [900.0, 390.0, 900.0]) {
      tester.view.physicalSize = Size(width, 1200);
      await tester.pumpAndSettle();
      expect(find.text('Blue'), findsNWidgets(2));
      expect(find.text('1.01'), width < 600 ? findsNothing : findsNWidgets(2));
      expect(find.text('hidden'), findsNothing);
      expect(find.byType(TextField), findsOneWidget);
      expect(find.text('Older'), findsOneWidget);
      expect(
        tester
            .widgetList<HugRecords>(find.byType(HugRecords))
            .first
            .snapshotView,
        'cards',
      );
    }
    await tester.enterText(find.byType(TextField), 'missing');
    await tester.pumpAndSettle();
    expect(find.text('Blue'), findsOneWidget);
    await _press(tester, 'Save');
    expect(find.text('Green'), findsNWidgets(2));
    expect(find.text('Blue'), findsNothing);
    expect(calls, ['open', 'read', 'submit', 'read']);
  });

  testWidgets('changing page clears old rows even on failure or late arrival', (
    tester,
  ) async {
    final pending = Completer<Data>();
    var reads = 0;
    await tester.pumpWidget(
      Application(
        request: (msg) async {
          if (msg['action'] == 'open') return {'root': _root};
          reads++;
          if (reads == 2) return pending.future;
          if (reads == 3) return {};
          return _page(reads == 1 ? 'First' : 'Current');
        },
      ),
    );
    await tester.pumpAndSettle();
    await _press(tester, 'Refresh');
    await _press(tester, 'Older');
    expect(find.text('First'), findsNothing);
    expect(find.textContaining('No snapshot available'), findsOneWidget);
    await _press(tester, 'Newest');
    pending.complete(_page('Late'));
    await tester.pumpAndSettle();
    expect(find.text('Current'), findsNWidgets(2));
    expect(find.text('Late'), findsNothing);
  });
  testWidgets('hidden reader cannot republish after another tab saves', (
    tester,
  ) async {
    final pending = Completer<Data>();
    final calls = <String>[];
    await tester.pumpWidget(
      Application(
        request: (msg) async {
          calls.add(msg['action']);
          return switch (msg['action']) {
            'open' => {
              'root': {
                'kind': 'column',
                'children': [
                  _snapshot,
                  {
                    'kind': 'tabs',
                    'children': [
                      {..._reader, 'label': 'History'},
                      {..._writer, 'label': 'Entry'},
                    ],
                  },
                ],
              },
            },
            'submit' => {'result': 'Done'},
            'read' => calls.length == 2 ? _page('First') : pending.future,
            _ => throw StateError('Unexpected call'),
          };
        },
      ),
    );
    await tester.pumpAndSettle();
    expect(find.text('First'), findsNWidgets(2));
    await _press(tester, 'Refresh');
    await _press(tester, 'Entry');
    await _press(tester, 'Save');
    pending.complete(_page('Late'));
    await tester.pumpAndSettle();
    expect(find.text('First', skipOffstage: false), findsNothing);
    expect(find.text('Late', skipOffstage: false), findsNothing);
    expect(find.textContaining('No snapshot available'), findsOneWidget);
    expect(calls, ['open', 'read', 'read', 'submit']);
  });

  for (final logout in [true, false]) {
    testWidgets(
      'discard mirrored data on ${logout ? "sign out" : "access denial"}',
      (tester) async {
        var reads = 0;
        final pending = Completer<Data>();
        await tester.pumpWidget(
          Application(
            request: (msg) async => switch (msg['action']) {
              'open' => {'sign_in': '/desk'},
              'sign_in' => {
                'access': 'test',
                'can_sign_out': true,
                'root': _root,
              },
              'sign_out' => {'signed_out': true},
              'read' => ++reads == 1 ? _page('Private') : pending.future,
              _ => throw StateError('Unexpected call'),
            },
          ),
        );
        await tester.pumpAndSettle();
        await tester.enterText(find.byType(TextField), 'test');
        await _press(tester, 'Sign in');
        expect(find.text('Private'), findsNWidgets(2));
        await _press(tester, 'Refresh');
        if (logout) await _press(tester, 'Sign out');
        pending.complete(logout ? _page('Late') : {'denied': true});
        await tester.pumpAndSettle();
        expect(
          find.textContaining(logout ? 'Signed out' : 'Access ended'),
          findsOneWidget,
        );
        expect(find.byType(HugRecords, skipOffstage: false), findsNothing);
        expect(find.text('Late'), findsNothing);
      },
    );
  }
}
