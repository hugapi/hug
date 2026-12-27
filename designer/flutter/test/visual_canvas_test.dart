import 'package:flutter_test/flutter_test.dart';
import 'package:hug_studio_flutter/main.dart' show Studio;
import 'package:hug_studio_flutter/projection.dart';
import 'package:material_ui/material_ui.dart';

import 'visual_design_test.dart' show visualSource, exportKey;

void main() {
  testWidgets('Project opens on editable layers and stale save retains draft', (
    t,
  ) async {
    t.view.devicePixelRatio = 1;
    t.view.physicalSize = const Size(1460, 920);
    addTearDown(t.view.resetPhysicalSize);
    addTearDown(t.view.resetDevicePixelRatio);
    final calls = <Data>[];
    Data success(Data result) => {'ok': true, 'result': result};
    await t.pumpWidget(
      Studio(
        request: (r) async {
          calls.add(r);
          switch (r['op']) {
            case 'project':
              return success({
                'version': 1,
                'targets': <Data>[],
                'adaptive': {'visual': visualSource()},
              });
            case 'adaptive_layout':
              if (!r.containsKey('digest'))
                return success({
                  'digest': 'snapshot',
                  'diff': '+Added heading',
                });
              return {'ok': false, 'error': 'Changed on disk'};
            default:
              throw StateError('Unexpected operation');
          }
        },
      ),
    );
    await t.pumpAndSettle();
    expect(calls.single['op'], 'project');
    expect(find.text('Project overview'), findsNothing);
    expect(find.text('Layers'), findsOneWidget);
    await t.tap(find.byTooltip('Exclude Export activity'));
    await t.pumpAndSettle();
    expect(find.byTooltip('Restore Export activity'), findsOneWidget);
    await t.tap(find.text('Add heading'));
    await t.pumpAndSettle();
    await t.enterText(
      find.byWidgetPredicate(
        (w) => w is TextField && w.decoration?.labelText == 'Heading text',
      ),
      'Field notes',
    );
    await t.pumpAndSettle();
    await t.tap(find.text('Review changes'));
    await t.pump();
    await t.pump(const Duration(milliseconds: 350));
    expect(find.text('+Added heading'), findsOneWidget);
    final review = calls.last;
    expect(review['visual']['blocks'].single['text'], 'Field notes');
    expect(review['organization']['hidden'], [exportKey]);
    expect(review.containsKey('digest'), isFalse);
    await t.tap(find.text('Save changes'));
    await t.pumpAndSettle();
    expect(calls.last, {...review, 'digest': 'snapshot'});
    expect(find.text('Changed on disk'), findsOneWidget);
    expect(find.text('Field notes'), findsWidgets);
    expect(calls.length, 3);
    await t.pumpWidget(const SizedBox());
  });
}
