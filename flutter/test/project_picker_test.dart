import 'package:flutter_test/flutter_test.dart';
import 'package:hug_flutter/application.dart';
import 'package:material_ui/material_ui.dart';

void main() {
  testWidgets('a package is the root of both search and Up navigation', (
    tester,
  ) async {
    const scope = 'shop.north';
    Future<Data> request(Data msg) async {
      if (msg['action'] == 'search') {
        return {
          'project': {
            'query': 'portal',
            'scope': scope,
            'matches': [
              {
                'module': 'shop.north.portal',
                'name': 'home',
                'signature': '()',
                'doc': '',
              },
            ],
          },
        };
      }
      final module = msg['module'] ?? scope;
      expect(module, anyOf(scope, 'shop.north.portal'));
      return {
        'project': {
          'scope': scope,
          'module': module,
          'modules': <Data>[],
          if (module != scope) 'requires_context': true,
        },
      };
    }

    await tester.pumpWidget(Application(request: request));
    await tester.pumpAndSettle();
    expect(find.bySemanticsLabel('Refresh'), findsOneWidget);
    final search = find.bySemanticsLabel('Search package $scope');
    expect(search, findsOneWidget);
    final up = find.bySemanticsLabel('Up to parent');
    expect(up, findsNothing);
    await tester.enterText(find.byType(TextField), 'portal');
    await tester.pump();
    expect(search, findsOneWidget);
    await tester.tap(search);
    await tester.pumpAndSettle();
    expect(up, findsOneWidget);
    await tester.tap(up);
    await tester.pumpAndSettle();
    expect(up, findsNothing);
    await tester.enterText(find.byType(TextField), 'portal');
    await tester.testTextInput.receiveAction(TextInputAction.search);
    await tester.pumpAndSettle();
    await tester.tap(find.text('shop.north.portal.home()'));
    await tester.pumpAndSettle();
    expect(find.textContaining('--sign-in'), findsOneWidget);
    await tester.tap(up);
    await tester.pumpAndSettle();
    expect(up, findsNothing);
  });

  testWidgets('browse, search and review before importing a module', (
    tester,
  ) async {
    tester.view.devicePixelRatio = 1;
    tester.view.physicalSize = const Size(340, 680);
    addTearDown(tester.view.reset);
    final messages = <Data>[];
    var version = 0;
    Future<Data> request(Data msg) async {
      messages.add(msg);
      switch (msg['action']) {
        case 'open':
          return {
            'project': {
              'module': '',
              'modules': [
                {'name': 'shop', 'kind': 'package'},
              ],
            },
          };
        case 'search':
          expect(msg['query'], 'quote');
          return {
            'project': {
              'query': 'quote',
              'matches': [
                for (final module in ['other', 'shop.billing'])
                  {
                    'name': 'quote',
                    'module': module,
                    'signature': '(weight: float)',
                    'doc': 'Postage',
                  },
              ],
            },
          };
        case 'browse':
          if (msg['module'] == 'shop') {
            return {
              'project': {
                'module': 'shop',
                'modules': [
                  {'name': 'shop.billing', 'kind': 'source'},
                ],
              },
            };
          }
          expect(msg['module'], 'shop.billing');
          return {
            'project': {
              'module': 'shop.billing',
              'file': 'shop/billing.py',
              'initializers': ['shop/__init__.py'],
              'modules': [],
              'review': 'ticket-${++version}',
              'capability': 'forms',
              'callables': [
                {
                  'name': 'quote',
                  'signature': '(weight: float)',
                  'doc': 'Postage',
                  'evidence': 'source',
                },
              ],
              'sections': [
                {
                  'names': ['quote'],
                },
              ],
            },
          };
        case 'activate':
          expect(msg, {
            'action': 'activate',
            'review': 'ticket-$version',
            'trusted': true,
          });
          if (version == 2) {
            return {'error': 'Source changed. Refresh and review it again.'};
          }
          return {
            'root': {'kind': 'text', 'text': 'Opened billing'},
          };
        default:
          throw StateError('Unexpected message $msg');
      }
    }

    Future<void> press(Finder finder) async {
      await tester.ensureVisible(finder);
      await tester.tap(finder);
      await tester.pumpAndSettle();
    }

    await tester.pumpWidget(Application(request: request));
    await tester.pumpAndSettle();
    await press(find.text('shop'));
    await press(find.text('shop.billing'));
    await press(find.bySemanticsLabel('Up to parent'));
    await tester.enterText(find.byType(TextField), 'quote');
    await tester.pumpAndSettle();
    await tester.testTextInput.receiveAction(TextInputAction.search);
    await tester.pumpAndSettle();
    expect(find.text('other.quote(weight: float)'), findsOneWidget);
    await press(find.text('shop.billing.quote(weight: float)'));
    final review = find.text('Review shop/billing.py');
    await press(review);
    expect(find.textContaining('shop/__init__.py'), findsOneWidget);
    expect(find.text('Tools: quote'), findsOneWidget);
    await press(find.text('Cancel'));
    expect(messages.where((msg) => msg['action'] == 'activate'), isEmpty);
    await press(review);
    await press(find.text('Trust and open'));
    expect(find.textContaining('Source changed'), findsOneWidget);
    expect(
      tester.widget<FilledButton>(find.byType(FilledButton)).onPressed,
      isNull,
    );
    await press(find.bySemanticsLabel('Refresh'));
    await press(review);
    await press(find.text('Trust and open'));
    expect(find.text('Opened billing'), findsOneWidget);
    expect(messages.where((msg) => msg['action'] == 'activate').length, 2);
  });

  testWidgets(
    'content-only review omits execution warnings but still checks the receipt',
    (tester) async {
      final calls = <Data>[];
      await tester.pumpWidget(
        Application(
          request: (message) async {
            calls.add(message);
            if (message['action'] == 'open') {
              return {
                'project': {
                  'module': 'desk',
                  'file': 'desk.py',
                  'review': 'visual-review',
                  'content_only': true,
                  'capability': 'forms',
                  'sections': [],
                  'initializers': [],
                  'modules': [],
                },
              };
            }
            return {
              'root': {'kind': 'heading', 'text': 'Workshop reminders'},
            };
          },
        ),
      );
      await tester.pumpAndSettle();
      await tester.tap(find.text('Review desk.py'));
      await tester.pumpAndSettle();
      expect(
        find.textContaining('without importing the module'),
        findsOneWidget,
      );
      expect(find.text('Trust and open'), findsNothing);
      await tester.tap(find.text('Cancel'));
      await tester.pumpAndSettle();
      expect(calls.length, 1);
      await tester.tap(find.text('Review desk.py'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Open screen'));
      await tester.pumpAndSettle();
      expect(calls.last, {
        'action': 'activate',
        'review': 'visual-review',
        'trusted': true,
      });
      expect(find.text('Workshop reminders'), findsOneWidget);
    },
  );
}
