import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:hug_studio_flutter/main.dart' show Studio;
import 'package:hug_studio_flutter/projection.dart';
import 'package:material_ui/material_ui.dart';

import 'visual_design_test.dart' show create, result, exportKey, visualSource;
import 'visual_responsive_test.dart' show click;

Future<void> open(
  WidgetTester t, {
  bool manual = false,
  double width = 1500,
}) async {
  t.view.devicePixelRatio = 1;
  t.view.physicalSize = Size(width, 1010);
  addTearDown(t.view.reset);
  final source = visualSource()..['snapshots'] = true;
  source['design']['blocks'] = <Data>[
    {'id': 'input', 'kind': 'tool', 'target': create},
    {'id': 'reader', 'kind': 'tool', 'target': result},
  ];
  source['organization']['hidden'].add(exportKey);
  source['results'] = {
    result: <String, dynamic>{
      'columns': ['title'],
      'copy_columns': <String>[],
      if (manual)
        'after': [create, exportKey]
      else
        'passive_after': [create, exportKey],
    },
  };
  if (manual) {
    source['organization']['hidden'].add(create);
    source['tools'][result]['fields'] = [
      {
        'name': 'station',
        'control': 'select',
        'type': 'str',
        'choices': ['All', 'Bench'],
        'label': 'Station',
        'required': false,
      },
    ];
    source['results'][result]['filters'] = [
      {
        'name': 'station',
        'label': 'Station',
        'choices': ['All', 'Bench'],
        'selected': 0,
      },
    ];
  }
  await t.pumpWidget(
    Studio(
      request: (msg) async {
        expect(msg, {'op': 'project'});
        return {
          'ok': true,
          'result': {
            'version': 1,
            'targets': <Data>[],
            'adaptive': {'visual': source},
          },
        };
      },
    ),
  );
  await t.pumpAndSettle();
  await t.tap(find.text('Compare'));
  await t.pumpAndSettle();
}

void main() {
  testWidgets(
    'A second view previews the same page in both panes and returns to its reader',
    (t) async {
      await open(t);
      await click(t, find.widgetWithText(ListTile, 'Activities'));
      await click(t, find.text('Add second view'));
      await click(t, find.text('Add cards view'));
      expect(find.text('Sample · Same loaded page'), findsNWidgets(2));
      await click(t, find.widgetWithText(ChoiceChip, 'Grid'));
      await click(t, find.text('Show original result'));
      expect(find.text('Add second view'), findsOneWidget);
      expect(t.takeException(), isNull);
    },
  );
  testWidgets(
    'Run details show exact field context and passive dependencies without starting anything',
    (t) async {
      await open(t);
      await click(t, find.byKey(const ValueKey('select:0:input/title')));
      final command = find.widgetWithText(
        TextButton,
        'Run from field create_activity.title',
      );
      expect(t.widget<TextButton>(command).onPressed, isNotNull);
      final detail = find.widgetWithText(TextButton, 'Run details');
      expect(t.getSemantics(detail).label, contains('Run details'));
      await click(t, find.text('Run details'));
      expect(find.text('Saved preview · activities.py'), findsOneWidget);
      expect(
        find.text('activities.py › create_activity › title'),
        findsOneWidget,
      );
      expect(find.textContaining('list snapshot for $result'), findsOneWidget);
      expect(
        find.textContaining('Refresh after success · $create'),
        findsOneWidget,
      );
      expect(find.textContaining(exportKey), findsNothing);
      await t.sendKeyEvent(LogicalKeyboardKey.escape);
      await t.pumpAndSettle();
      await click(t, find.byTooltip('Exclude Create activity'));
      await click(t, find.widgetWithText(ListTile, 'Activities'));
      final block = find.ancestor(
        of: find.textContaining('Run from result'),
        matching: find.byType(TextButton),
      );
      expect(t.widget<TextButton>(block).onPressed, isNull);
      expect(
        t
            .widget<TextButton>(find.widgetWithText(TextButton, 'Run app'))
            .onPressed,
        isNotNull,
      );
      await click(t, find.text('Save before Run'));
      expect(find.text('Draft preview · activities.py'), findsOneWidget);
      expect(find.textContaining('Choose Review changes'), findsOneWidget);
      await click(t, find.text('Close'));
      await click(t, find.byTooltip('Undo'));
      expect(find.text('Run details'), findsOneWidget);
    },
  );
  testWidgets('Restoring the last writer retires a manual field Run target', (
    t,
  ) async {
    await open(t, manual: true);
    await click(t, find.byKey(const ValueKey('select:0:reader/station')));
    expect(find.text('Run from field activities.station'), findsOneWidget);
    await click(t, find.byTooltip('Restore Create activity'));
    expect(find.text('Run from field activities.station'), findsNothing);
    expect(find.text('Run from result activities'), findsOneWidget);
    await click(t, find.text('Save before Run'));
    expect(
      find.textContaining('Showing this result can call $result'),
      findsOneWidget,
    );
    expect(find.textContaining(exportKey), findsNothing);
    await click(t, find.text('Close'));
    await click(t, find.byTooltip('Undo'));
    expect(find.text('Run from tool activities'), findsOneWidget);
    await click(t, find.byKey(const ValueKey('select:0:reader/station')));
    await click(t, find.byTooltip('Redo'));
    expect(find.text('Run from field activities.station'), findsNothing);
  });
  testWidgets('Run help remains reachable in a narrow window', (t) async {
    await open(t, width: 360);
    await click(t, find.text('Run details'));
    expect(find.textContaining('Desktop or Browser'), findsOneWidget);
    await click(t, find.text('Close'));
    expect(t.takeException(), isNull);
  });
}
