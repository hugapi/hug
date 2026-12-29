import 'dart:async';

import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:hug_flutter/application.dart';
import 'package:material_ui/material_ui.dart';

import 'table_filters_test.dart' show writer;

Data page(String view, {bool history = false, bool table = false}) => {
  'navigation': {
    'protected': true,
    'route': history ? '/history' : '/desk',
    'view': view,
    'back': history,
    'menu': [],
    'theme': <String, dynamic>{},
  },
  'root': {
    'kind': 'column',
    'children': [
      {'kind': 'heading', 'text': history ? 'History' : 'Desk'},
      if (!history) ...[
        writer,
        {'kind': 'link', 'text': 'View history', 'path': '/history'},
        {'kind': 'link', 'text': 'Manager'},
      ],
      if (table)
        {
          'kind': 'table',
          'id': 'recent',
          'title': 'Recent',
          'columns': ['Title'],
        },
    ],
  },
};

class Visit {
  Visit(this.t);
  final WidgetTester t;
  final calls = <Data>[];

  Future<void> start({bool table = false, Request? dispatch}) async {
    t.view.devicePixelRatio = 1;
    t.view.physicalSize = const Size(1100, 1000);
    addTearDown(t.view.reset);
    await t.pumpWidget(
      Application(
        request: (message) async {
          calls.add(message);
          switch (message['action']) {
            case 'open':
              return {'sign_in': '/desk'};
            case 'sign_in':
              return {
                'access': 'member',
                'can_sign_out': true,
                ...page('one', table: table),
              };
            case 'sign_out':
              return {'signed_out': true};
            default:
              if (dispatch != null) return dispatch(message);
              throw StateError('Unexpected request');
          }
        },
      ),
    );
    await t.pumpAndSettle();
    await t.enterText(find.byType(TextField), 'fictional');
    await t.tap(find.text('Sign in'));
    // The page may have a pending read. Don't wait for all animations.
    await t.pump();
    await t.pump(const Duration(milliseconds: 400));
    await t.pump();
    await t.pump();
    expect(find.text('Desk'), findsOneWidget);
    expect(find.text('Manager (unavailable)'), findsOneWidget);
    expect(calls.take(2), [
      {'action': 'open'},
      {'action': 'sign_in', 'authorization': 'fictional'},
    ]);
  }

  Future<void> tap(String label) async {
    await t.tap(find.text(label));
    await t.pump();
    await t.pump(const Duration(milliseconds: 400));
    await t.pump();
  }

  Future<void> leave() async {
    await tap('View history');
    await tap('Leave page');
  }
}

void main() {
  testWidgets(
    'Enter cancels by default, Leave and Back use fresh protected views',
    (t) async {
      final visit = Visit(t);
      await visit.start(
        dispatch: (m) async => switch (m['action']) {
          'navigate' => page('two', history: true),
          'back' => page('three'),
          'submit' => {'result': 'Saved'},
          _ => throw StateError('Unexpected request'),
        },
      );
      await t.enterText(find.byType(TextField), 'Unsent');
      await visit.tap('View history');
      await t.sendKeyEvent(LogicalKeyboardKey.enter);
      await t.pumpAndSettle();
      expect(find.text('Leave page'), findsNothing);
      expect(find.text('Unsent'), findsOneWidget);
      expect(visit.calls, hasLength(2));
      await visit.leave();
      await t.pumpAndSettle();
      expect(find.text('History'), findsOneWidget);
      expect(find.text('Unsent', skipOffstage: false), findsNothing);
      expect(find.bySemanticsLabel('Back'), findsOneWidget);
      await t.tap(find.byIcon(Icons.arrow_back));
      await t.pumpAndSettle();
      expect(find.text('Desk'), findsOneWidget);
      expect(
        t.widget<TextField>(find.byType(TextField)).controller!.text,
        isEmpty,
      );
      await t.enterText(find.byType(TextField), 'New draft');
      await visit.tap('Save');
      expect(visit.calls.skip(2), [
        {
          'action': 'navigate',
          'path': '/history',
          'view': 'one',
          'access': 'member',
        },
        {'action': 'back', 'view': 'two', 'access': 'member'},
        {
          'action': 'submit',
          'view': 'three',
          'access': 'member',
          'id': 'save',
          'values': {'note': 'New draft'},
        },
      ]);
    },
  );

  testWidgets(
    'pending writes keep the user on the current page without automatic navigation',
    (t) async {
      final visit = Visit(t);
      final pending = Completer<Data>();
      await visit.start(dispatch: (_) => pending.future);
      await t.enterText(find.byType(TextField), 'Unsent');
      await visit.tap('Save');
      await visit.tap('View history');
      expect(find.textContaining('Wait for the result'), findsOneWidget);
      expect(find.text('Leave page'), findsNothing);
      pending.complete({'result': 'Saved', 'next_page': '/history'});
      await t.pumpAndSettle();
      expect(find.text('Saved'), findsOneWidget);
      expect(visit.calls.map((m) => m['action']), [
        'open',
        'sign_in',
        'submit',
      ]);
    },
  );

  testWidgets(
    'denied read dismisses an open leave confirmation and clears the draft',
    (t) async {
      final visit = Visit(t);
      final read = Completer<Data>();
      await visit.start(table: true, dispatch: (_) => read.future);
      await t.enterText(find.byType(TextField), 'Unsent');
      await visit.tap('View history');
      expect(find.text('Leave page'), findsOneWidget);
      read.complete({'denied': true});
      await t.pumpAndSettle();
      expect(find.textContaining('Access ended.'), findsOneWidget);
      expect(find.text('Leave page', skipOffstage: false), findsNothing);
      expect(find.text('Unsent', skipOffstage: false), findsNothing);
      expect(visit.calls.map((m) => m['action']), ['open', 'sign_in', 'read']);
      expect(visit.calls.last['view'], 'one');
    },
  );

  testWidgets(
    'a lost transition offers sign out without promising draft recovery',
    (t) async {
      final visit = Visit(t);
      await visit.start(dispatch: (_) async => throw StateError('Interrupted'));
      await visit.leave();
      await t.pumpAndSettle();
      expect(
        find.textContaining('Could not confirm which page'),
        findsOneWidget,
      );
      expect(find.textContaining('Keep this tab open'), findsNothing);
      expect(find.text('Check connection'), findsNothing);
      expect(find.text('Desk'), findsNothing);
      await visit.tap('Sign out');
      expect(find.textContaining('Signed out.'), findsOneWidget);
      expect(visit.calls.map((m) => m['action']), [
        'open',
        'sign_in',
        'navigate',
        'sign_out',
      ]);
    },
  );

  testWidgets('sign out while leaving never redisplays a late destination', (
    t,
  ) async {
    final visit = Visit(t);
    final pending = Completer<Data>();
    await visit.start(dispatch: (_) => pending.future);
    await visit.leave();
    expect(visit.calls.last['action'], 'navigate');
    await visit.tap('Sign out');
    pending.complete(page('two', history: true));
    await t.pumpAndSettle();
    expect(find.textContaining('Signed out.'), findsOneWidget);
    expect(find.text('Desk', skipOffstage: false), findsNothing);
    expect(find.text('History', skipOffstage: false), findsNothing);
    expect(visit.calls.last, {'action': 'sign_out', 'access': 'member'});
  });

  testWidgets(
    'revoked Back clears the destination and never restores the origin',
    (t) async {
      final visit = Visit(t);
      await visit.start(
        dispatch: (m) async => m['action'] == 'navigate'
            ? page('two', history: true)
            : {'denied': true},
      );
      await visit.leave();
      await t.pumpAndSettle();
      await t.tap(find.byIcon(Icons.arrow_back));
      await t.pumpAndSettle();
      expect(visit.calls.last, {
        'action': 'back',
        'access': 'member',
        'view': 'two',
      });
      expect(find.textContaining('Access ended.'), findsOneWidget);
      expect(find.text('Desk', skipOffstage: false), findsNothing);
      expect(find.text('History', skipOffstage: false), findsNothing);
      expect(find.byIcon(Icons.arrow_back), findsNothing);
    },
  );

  for (final bad in <String, Object>{
    'protected': false,
    'view': 'one',
    'route': '/unrequested',
  }.entries) {
    testWidgets('guarded transition rejects mismatched ${bad.key}', (t) async {
      final visit = Visit(t);
      final reply = page('two', history: true);
      reply['navigation'][bad.key] = bad.value;
      await visit.start(dispatch: (_) async => reply);
      await visit.leave();
      await t.pumpAndSettle();
      expect(
        find.textContaining('Could not confirm which page'),
        findsOneWidget,
      );
      expect(find.text('Desk', skipOffstage: false), findsNothing);
      expect(find.text('History', skipOffstage: false), findsNothing);
      expect(visit.calls.map((m) => m['action']), [
        'open',
        'sign_in',
        'navigate',
      ]);
    });
  }
}
