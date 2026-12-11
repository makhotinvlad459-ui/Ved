// frontend/lib/screens/apple_catalog_screen.dart
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:provider/provider.dart';
import '../services/api_service.dart';

class AppleCatalogScreen extends StatefulWidget {
  const AppleCatalogScreen({super.key});

  @override
  State<AppleCatalogScreen> createState() => _AppleCatalogScreenState();
}

class _AppleCatalogScreenState extends State<AppleCatalogScreen> {
  bool _loading = true;
  String? _error;
  Map<String, dynamic> _catalog = {};
  String? _selectedCategory;
  final Set<String> _expandedFamilies = {};
  final TextEditingController _searchController = TextEditingController();
  String _query = '';

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void dispose() {
    _searchController.dispose();
    super.dispose();
  }

  Future<void> _load() async {
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final api = Provider.of<ApiService>(context, listen: false);
      final data = await api.getAppleCatalog();
      if (!mounted) return;
      setState(() {
        _catalog = data;
        _selectedCategory = data.keys.isNotEmpty ? data.keys.first : null;
        _loading = false;
      });
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _error = e.toString();
        _loading = false;
      });
    }
  }

  Future<void> _copy(String text, {String? label}) async {
    try {
      await Clipboard.setData(ClipboardData(text: text));
    } catch (_) {}
    if (!mounted) return;
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(
        content: Text(label ?? 'Скопировано: $text'),
        duration: const Duration(seconds: 2),
        behavior: SnackBarBehavior.floating,
      ),
    );
  }

  Map<String, dynamic> _filteredCatalog() {
    if (_query.trim().isEmpty) return _catalog;
    final q = _query.trim().toLowerCase();
    final result = <String, dynamic>{};

    _catalog.forEach((cat, familiesRaw) {
      final families = familiesRaw as Map<String, dynamic>;
      final matchedFamilies = <String, dynamic>{};

      families.forEach((fam, variantsRaw) {
        final variants = (variantsRaw as List).cast<Map<String, dynamic>>();
        final matchedVariants = <Map<String, dynamic>>[];

        for (final v in variants) {
          final variantName = (v['variant'] as String? ?? '').toLowerCase();
          final codes = (v['model_numbers'] as List?)?.cast<String>() ?? [];

          final famMatch = fam.toLowerCase().contains(q);
          final varMatch = variantName.contains(q);
          final codeMatch = codes.any((c) => c.toLowerCase().contains(q));

          if (famMatch || varMatch || codeMatch) {
            matchedVariants.add(v);
          }
        }

        if (matchedVariants.isNotEmpty) {
          matchedFamilies[fam] = matchedVariants;
        }
      });

      if (matchedFamilies.isNotEmpty) {
        result[cat] = matchedFamilies;
      }
    });

    return result;
  }

  @override
  Widget build(BuildContext context) {
    final isDark = Theme.of(context).brightness == Brightness.dark;

    return Scaffold(
      appBar: AppBar(
        title: const Text('Справочник Apple'),
        leading: IconButton(
          icon: const Icon(Icons.arrow_back),
          onPressed: () => Navigator.pop(context),
        ),
        actions: [
          IconButton(
            tooltip: 'Обновить',
            icon: const Icon(Icons.refresh),
            onPressed: _loading ? null : _load,
          ),
        ],
        bottom: PreferredSize(
          preferredSize: const Size.fromHeight(56),
          child: Padding(
            padding: const EdgeInsets.fromLTRB(12, 0, 12, 8),
            child: TextField(
              controller: _searchController,
              onChanged: (v) => setState(() => _query = v),
              decoration: InputDecoration(
                hintText: 'Поиск: iPhone 18, A3449, M5...',
                prefixIcon: const Icon(Icons.search),
                suffixIcon: _query.isEmpty
                    ? null
                    : IconButton(
                        icon: const Icon(Icons.clear),
                        onPressed: () {
                          _searchController.clear();
                          setState(() => _query = '');
                        },
                      ),
                filled: true,
                fillColor: isDark ? Colors.grey.shade900 : Colors.grey.shade100,
                border: OutlineInputBorder(
                  borderRadius: BorderRadius.circular(12),
                  borderSide: BorderSide.none,
                ),
                contentPadding: const EdgeInsets.symmetric(vertical: 0),
              ),
            ),
          ),
        ),
      ),
      // === SelectionArea: позволяет выделять мышью через несколько виджетов ===
      body: SelectionArea(
        child: _loading
            ? const Center(child: CircularProgressIndicator())
            : _error != null
                ? _buildError()
                : _buildContent(isDark),
      ),
    );
  }

  Widget _buildError() {
    return Center(
      child: Padding(
        padding: const EdgeInsets.all(24),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            const Icon(Icons.error_outline, size: 48, color: Colors.red),
            const SizedBox(height: 12),
            Text('Не удалось загрузить справочник',
                style: Theme.of(context).textTheme.titleMedium),
            const SizedBox(height: 8),
            Text(_error ?? '',
                textAlign: TextAlign.center,
                style: const TextStyle(color: Colors.grey)),
            const SizedBox(height: 16),
            ElevatedButton(onPressed: _load, child: const Text('Повторить')),
          ],
        ),
      ),
    );
  }

  Widget _buildContent(bool isDark) {
    final filtered = _filteredCatalog();

    if (filtered.isEmpty) {
      return Center(
        child: Padding(
          padding: const EdgeInsets.all(24),
          child: Text(
            _query.isEmpty
                ? 'Справочник пуст'
                : 'Ничего не найдено по запросу «$_query»',
            style: const TextStyle(color: Colors.grey),
          ),
        ),
      );
    }

    final categories = filtered.keys.toList();
    final activeCategory = _query.isNotEmpty
        ? categories.first
        : (_selectedCategory != null && filtered.containsKey(_selectedCategory)
            ? _selectedCategory!
            : categories.first);

    final families = filtered[activeCategory] as Map<String, dynamic>;

    final isWide = MediaQuery.of(context).size.width >= 900;

    if (isWide) {
      return Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          SizedBox(
            width: 260,
            child: _CategoryList(
              categories: categories,
              selected: activeCategory,
              counts: {
                for (final c in categories)
                  c: (filtered[c] as Map<String, dynamic>).length
              },
              onSelect: (cat) => setState(() {
                _selectedCategory = cat;
                _expandedFamilies.clear();
              }),
            ),
          ),
          const VerticalDivider(width: 1),
          Expanded(
            child: _FamilyList(
              families: families,
              expanded: _expandedFamilies,
              onToggle: (fam) => setState(() {
                if (_expandedFamilies.contains(fam)) {
                  _expandedFamilies.remove(fam);
                } else {
                  _expandedFamilies.add(fam);
                }
              }),
              onCopy: _copy,
              autoExpand: _query.isNotEmpty,
            ),
          ),
        ],
      );
    }

    return Column(
      children: [
        Padding(
          padding: const EdgeInsets.all(12),
          child: DropdownButtonFormField<String>(
            value: activeCategory,
            isExpanded: true,
            decoration: const InputDecoration(
              labelText: 'Категория',
              border: OutlineInputBorder(),
            ),
            items: categories
                .map((c) => DropdownMenuItem(value: c, child: Text(c)))
                .toList(),
            onChanged: (cat) {
              if (cat == null) return;
              setState(() {
                _selectedCategory = cat;
                _expandedFamilies.clear();
              });
            },
          ),
        ),
        Expanded(
          child: _FamilyList(
            families: families,
            expanded: _expandedFamilies,
            onToggle: (fam) => setState(() {
              if (_expandedFamilies.contains(fam)) {
                _expandedFamilies.remove(fam);
              } else {
                _expandedFamilies.add(fam);
              }
            }),
            onCopy: _copy,
            autoExpand: _query.isNotEmpty,
          ),
        ),
      ],
    );
  }
}

class _CategoryList extends StatelessWidget {
  final List<String> categories;
  final String? selected;
  final Map<String, int> counts;
  final ValueChanged<String> onSelect;

  const _CategoryList({
    required this.categories,
    required this.selected,
    required this.counts,
    required this.onSelect,
  });

  @override
  Widget build(BuildContext context) {
    final isDark = Theme.of(context).brightness == Brightness.dark;
    return ListView.builder(
      padding: const EdgeInsets.symmetric(vertical: 8),
      itemCount: categories.length,
      itemBuilder: (context, i) {
        final cat = categories[i];
        final isActive = cat == selected;
        return ListTile(
          dense: true,
          selected: isActive,
          selectedTileColor: isDark
              ? Colors.blue.withOpacity(0.15)
              : Colors.blue.withOpacity(0.08),
          title: Text(cat),
          trailing: Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              Text(
                '${counts[cat] ?? 0}',
                style: TextStyle(
                  fontSize: 12,
                  color: isDark ? Colors.grey.shade400 : Colors.grey.shade600,
                ),
              ),
              if (isActive) ...[
                const SizedBox(width: 4),
                Icon(Icons.chevron_right,
                    color: isDark ? Colors.blue.shade300 : Colors.blue),
              ],
            ],
          ),
          onTap: () => onSelect(cat),
        );
      },
    );
  }
}

/// Список семейств БЕЗ ExpansionTile — карточка с кнопкой «развернуть».
/// Всё внутри — SelectableText, поэтому SelectionArea на уровне body
/// позволяет выделять мышью сразу несколько номеров через разные чипы.
class _FamilyList extends StatelessWidget {
  final Map<String, dynamic> families;
  final Set<String> expanded;
  final ValueChanged<String> onToggle;
  final void Function(String text, {String? label}) onCopy;
  final bool autoExpand;

  const _FamilyList({
    required this.families,
    required this.expanded,
    required this.onToggle,
    required this.onCopy,
    this.autoExpand = false,
  });

  @override
  Widget build(BuildContext context) {
    if (families.isEmpty) {
      return const Center(child: Text('В этой категории пока нет моделей'));
    }

    final familyNames = families.keys.toList()..sort();

    return ListView.builder(
      padding: const EdgeInsets.symmetric(vertical: 8),
      itemCount: familyNames.length,
      itemBuilder: (context, i) {
        final fam = familyNames[i];
        final variants = (families[fam] as List).cast<Map<String, dynamic>>();
        final isOpen = autoExpand || expanded.contains(fam);
        return _FamilyCard(
          family: fam,
          variants: variants,
          isOpen: isOpen,
          onToggle: () => onToggle(fam),
          onCopy: onCopy,
        );
      },
    );
  }
}

class _FamilyCard extends StatelessWidget {
  final String family;
  final List<Map<String, dynamic>> variants;
  final bool isOpen;
  final VoidCallback onToggle;
  final void Function(String text, {String? label}) onCopy;

  const _FamilyCard({
    required this.family,
    required this.variants,
    required this.isOpen,
    required this.onToggle,
    required this.onCopy,
  });

  @override
  Widget build(BuildContext context) {
    final isDark = Theme.of(context).brightness == Brightness.dark;
    final allCodes = variants
        .expand((v) => (v['model_numbers'] as List?)?.cast<String>() ?? [])
        .toList();

    return Card(
      margin: const EdgeInsets.symmetric(horizontal: 12, vertical: 4),
      color: Theme.of(context).cardColor,
      elevation: 0,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(12),
        side: BorderSide(
          color: isDark ? Colors.grey.shade800 : Colors.grey.shade200,
        ),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          // ============ ЗАГОЛОВОК ============
          InkWell(
            onTap: onToggle,
            borderRadius: BorderRadius.circular(12),
            child: Padding(
              padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
              child: Row(
                children: [
                  Icon(
                    isOpen ? Icons.expand_less : Icons.expand_more,
                    size: 22,
                    color: isDark ? Colors.grey.shade400 : Colors.grey.shade600,
                  ),
                  const SizedBox(width: 8),
                  Expanded(
                    child: SelectableText(
                      family,
                      style: const TextStyle(
                        fontWeight: FontWeight.w600,
                        fontSize: 15,
                      ),
                    ),
                  ),
                  if (allCodes.isNotEmpty)
                    InkWell(
                      onTap: () => onCopy(
                        allCodes.join(', '),
                        label: 'Скопировано ${allCodes.length} номеров',
                      ),
                      borderRadius: BorderRadius.circular(6),
                      child: Padding(
                        padding: const EdgeInsets.symmetric(
                            horizontal: 6, vertical: 4),
                        child: Row(
                          mainAxisSize: MainAxisSize.min,
                          children: [
                            Icon(Icons.copy,
                                size: 14,
                                color: isDark
                                    ? Colors.blue.shade300
                                    : Colors.blue),
                            const SizedBox(width: 4),
                            Text(
                              'все (${allCodes.length})',
                              style: TextStyle(
                                fontSize: 11,
                                color: isDark
                                    ? Colors.blue.shade300
                                    : Colors.blue,
                              ),
                            ),
                          ],
                        ),
                      ),
                    ),
                ],
              ),
            ),
          ),
          // ============ СОДЕРЖИМОЕ ============
          if (isOpen) ...[
            const Divider(height: 1),
            Padding(
              padding: const EdgeInsets.fromLTRB(16, 8, 16, 12),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: variants.map((v) {
                  final codes =
                      (v['model_numbers'] as List?)?.cast<String>() ?? [];
                  final variantName = v['variant'] as String? ?? '—';
                  final released = v['released'] as String?;
                  return Padding(
                    padding: const EdgeInsets.symmetric(vertical: 6),
                    child: Row(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Expanded(
                          flex: 3,
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              SelectableText(
                                variantName,
                                style: const TextStyle(fontSize: 14),
                              ),
                              if (released != null)
                                SelectableText(
                                  released,
                                  style: const TextStyle(
                                      fontSize: 11, color: Colors.grey),
                                ),
                            ],
                          ),
                        ),
                        const SizedBox(width: 12),
                        Expanded(
                          flex: 2,
                          child: codes.isEmpty
                              ? const SelectableText(
                                  '—',
                                  style: TextStyle(color: Colors.grey),
                                )
                              : Wrap(
                                  spacing: 6,
                                  runSpacing: 4,
                                  children: codes
                                      .map((c) => GestureDetector(
                                            onTap: () => onCopy(
                                              c,
                                              label: 'Скопировано: $c',
                                            ),
                                            child: Container(
                                              padding:
                                                  const EdgeInsets.symmetric(
                                                      horizontal: 8,
                                                      vertical: 2),
                                              decoration: BoxDecoration(
                                                color: isDark
                                                    ? Colors.blue.shade900
                                                        .withOpacity(0.4)
                                                    : Colors.blue.shade50,
                                                borderRadius:
                                                    BorderRadius.circular(6),
                                              ),
                                              // Номер модели — SelectableText,
                                              // поэтому SelectionArea позволяет
                                              // выделить несколько через разные чипы
                                              child: SelectableText(
                                                c,
                                                style: TextStyle(
                                                  fontSize: 12,
                                                  fontFamily: 'monospace',
                                                  color: isDark
                                                      ? Colors.blue.shade200
                                                      : Colors.blue.shade800,
                                                ),
                                              ),
                                            ),
                                          ))
                                      .toList(),
                                ),
                        ),
                      ],
                    ),
                  );
                }).toList(),
              ),
            ),
          ],
        ],
      ),
    );
  }
}