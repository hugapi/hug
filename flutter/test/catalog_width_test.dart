import 'dart:ui' show SemanticsRole;

import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:hug_flutter/application.dart';
import 'package:material_ui/material_ui.dart';

void main() {
  const root = 'very_long_installed_package_with_several_components';
  const distribution = 'example-distribution-with-a-long-installed-name';
  final calls = <Data>[];
  const failure =
      'Installed package metadata is unavailable. Check the environment and try again.';

  Future<void> open(
    WidgetTester tester, {
    bool empty = false,
    bool denied = false,
  }) async {
    calls.clear();
    await tester.pumpWidget(
      Application(
        request: (message) async {
          calls.add(message);
          switch (message['action']) {
            case 'open':
              return {
                'explorer': <String, dynamic>{
                  'workspace': true,
                  'modules': [
                    if (!empty) {'name': 'math', 'kind': 'module'},
                  ],
                },
              };
            case 'launcher':
              return {'error': 'No project'};
            case 'packages':
              if (denied) return {'error': failure};
              return {
                'packages': [
                  {
                    'name': distribution,
                    'roots': [root],
                  },
                ],
              };
            case 'catalog':
              return {
                'external': true,
                'workspace': true,
                'modules': [
                  {'name': root, 'kind': 'package'},
                ],
              };
            case 'describe':
              return {
                'name': root,
                'symbols': [],
                'doc': 'Package documentation.',
                'children': [
                  {'name': '$root.child', 'kind': 'module'},
                ],
              };
            default:
              throw StateError('Unexpected $message');
          }
        },
      ),
    );
    await tester.pumpAndSettle();
  }

  Future<void> picker(WidgetTester tester) async {
    await tester.sendKeyDownEvent(LogicalKeyboardKey.altLeft);
    await tester.sendKeyEvent(LogicalKeyboardKey.keyL);
    await tester.pumpAndSettle();
    await tester.sendKeyUpEvent(LogicalKeyboardKey.altLeft);
    await tester.ensureVisible(find.text('Installed packages'));
    await tester.tap(find.text('Installed packages'));
    await tester.pumpAndSettle();
  }

  testWidgets('resizing an active catalog preserves keyboard search', (
    tester,
  ) async {
    tester.view.devicePixelRatio = 1;
    tester.view.physicalSize = const Size(720, 680);
    addTearDown(tester.view.reset);
    await open(tester);
    await tester.enterText(find.byType(TextField), 'math');
    await tester.pumpAndSettle();
    for (final size in [
      const Size(320, 300),
      const Size(320, 640),
      const Size(720, 680),
    ]) {
      tester.view.physicalSize = size;
      await tester.pumpAndSettle();
      final field = tester.widget<TextField>(find.byType(TextField));
      expect(field.focusNode!.hasFocus, isTrue, reason: '$size');
      expect(field.controller!.text, 'math');
    }
    expect(calls.map((c) => c['action']), ['open']);
  });

  testWidgets('package discovery failure can be read and dismissed', (
    tester,
  ) async {
    tester.view.devicePixelRatio = 1;
    tester.view.physicalSize = const Size(320, 480);
    addTearDown(tester.view.reset);
    await open(tester, denied: true);
    await picker(tester);
    await tester.ensureVisible(find.text(failure));
    await tester.pumpAndSettle();
    expect(find.text(failure).hitTestable(), findsOneWidget);
    await tester.sendKeyEvent(LogicalKeyboardKey.escape);
    await tester.pumpAndSettle();
    expect(find.text('Search modules'), findsOneWidget);
    expect(calls.map((c) => c['action']), ['open', 'launcher', 'packages']);
  });

  testWidgets('catalog actions fit a narrow pane inside a wider view', (
    tester,
  ) async {
    await tester.binding.setSurfaceSize(const Size(320, 640));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    await open(tester, empty: true);
    expect(find.byTooltip('Objects').hitTestable(), findsOneWidget);
    expect(find.byTooltip('Launcher').hitTestable(), findsOneWidget);
    expect(find.text('No matches').hitTestable(), findsOneWidget);
    final status = tester
        .getSemantics(find.text('No matches'))
        .getSemanticsData();
    expect(status.label, 'No matches');
    expect(status.role, SemanticsRole.status);
  });

  testWidgets(
    'large text keeps installed package and module search reachable',
    (tester) async {
      tester.view.devicePixelRatio = 1;
      tester.view.physicalSize = const Size(320, 480);
      tester.platformDispatcher.textScaleFactorTestValue = 2;
      addTearDown(tester.view.reset);
      addTearDown(tester.platformDispatcher.clearTextScaleFactorTestValue);
      await open(tester);
      Future<void> key(LogicalKeyboardKey key) async {
        await tester.sendKeyEvent(key);
        await tester.pumpAndSettle();
      }

      await picker(tester);
      expect(
        tester.getSemantics(find.byType(TextField).last).label,
        'Search installed packages',
      );
      Future<void> typeWithKeyboard(String text) async {
        tester.view.viewInsets = const FakeViewPadding(bottom: 200);
        await tester.pumpAndSettle();
        final field = find.byType(TextField).last;
        await tester.enterText(field, text);
        await tester.pumpAndSettle();
        expect(field.hitTestable(), findsOneWidget);
        tester.view.resetViewInsets();
        await tester.pumpAndSettle();
      }

      await typeWithKeyboard('no-such-package');
      expect(find.text('No matching import names.'), findsOneWidget);
      await tester.enterText(find.byType(TextField).last, 'distribution');
      await tester.pumpAndSettle();
      expect(find.text(distribution), findsOneWidget);
      expect(find.text('import $root'), findsOneWidget);
      await key(LogicalKeyboardKey.tab);
      await key(LogicalKeyboardKey.enter);
      expect(calls.last, {'action': 'catalog', 'target': root});
      await typeWithKeyboard('components');
      expect(find.text('1 module'), findsOneWidget);
      await tester.testTextInput.receiveAction(TextInputAction.done);
      await tester.pumpAndSettle();
      expect(calls.last, {'action': 'describe', 'module': root});
      final about = find.text('About $root');
      Future<void> reveal(Finder target) async {
        await tester.scrollUntilVisible(
          target,
          120,
          scrollable: find
              .descendant(
                of: find.byType(CustomScrollView),
                matching: find.byType(Scrollable),
              )
              .first,
        );
      }

      await reveal(about);
      await tester.pumpAndSettle();
      await tester.tapAt(tester.getTopLeft(about) + const Offset(12, 12));
      await tester.pumpAndSettle();
      await tester.ensureVisible(find.text('Package documentation.'));
      await tester.pumpAndSettle();
      expect(find.text('Package documentation.').hitTestable(), findsOneWidget);
      await key(LogicalKeyboardKey.escape);
      await tester.enterText(find.byType(TextField), 'child');
      await tester.pumpAndSettle();
      await reveal(find.text('$root.child'));
      expect(find.text('$root.child'), findsOneWidget);
      await tester.sendKeyDownEvent(LogicalKeyboardKey.controlLeft);
      await key(LogicalKeyboardKey.keyF);
      await tester.sendKeyUpEvent(LogicalKeyboardKey.controlLeft);
      expect(find.byType(TextField).hitTestable(), findsOneWidget);
      final field = tester.widget<TextField>(find.byType(TextField));
      expect(
        field.controller!.selection.textInside(field.controller!.text),
        'child',
      );
      expect(
        tester.getSemantics(find.byType(TextField)).label,
        'Search symbols and modules',
      );
      await key(LogicalKeyboardKey.escape);
      expect(
        tester.widget<TextField>(find.byType(TextField)).focusNode!.hasFocus,
        isTrue,
      );
      expect(calls.map((c) => c['action']), [
        'open',
        'launcher',
        'packages',
        'catalog',
        'describe',
      ]);
    },
  );
}
