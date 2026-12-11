// frontend/lib/screens/apple_catalog_screen.dart
import 'package:flutter/material.dart';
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

  @override
  void initState() {
    super.initState();
    _load();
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
      ),
      body: _loading
          ? const Center(child: CircularProgressIndicator())
          : _error != null
              ? _buildError()
              : _buildContent(isDark),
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
            Text('Не удалось загрузить справочник', style: Theme.of(context).textTheme.titleMedium),
            const SizedBox(height: 8),
            Text(_error ?? '', textAlign: TextAlign.center, style: const TextStyle(color: Colors.grey)),
            const SizedBox(height: 16),
            ElevatedButton(onPressed: _load, child: const Text('Повторить')),
          ],
        ),
      ),
    );
  }

  Widget _buildContent(bool isDark) {
    if (_catalog.isEmpty) {
      return const Center(child: Text('Справочник пуст'));
    }

    final categories = _catalog.keys.toList();
    final families = _selectedCategory == null
        ? <String, dynamic>{}
        : (_catalog[_selectedCategory] as Map<String, dynamic>);

    final isWide = MediaQuery.of(context).size.width >= 900;

    if (isWide) {
      return Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          // Левая колонка — категории
          SizedBox(
            width: 260,
            child: _CategoryList(
              categories: categories,
              selected: _selectedCategory,
              onSelect: (cat) => setState(() {
                _selectedCategory = cat;
                _expandedFamilies.clear();
              }),
            ),
          ),
          const VerticalDivider(width: 1),
          // Правая колонка — семейства и варианты
          Expanded(child: _FamilyList(
            families: families,
            expanded: _expandedFamilies,
            onToggle: (fam) => setState(() {
              if (_expandedFamilies.contains(fam)) {
                _expandedFamilies.remove(fam);
              } else {
                _expandedFamilies.add(fam);
              }
            }),
          )),
        ],
      );
    }

    // Узкий экран: категория — выпадающий список сверху
    return Column(
      children: [
        Padding(
          padding: const EdgeInsets.all(12),
          child: DropdownButtonFormField<String>(
            value: _selectedCategory,
            isExpanded: true,
            decoration: const InputDecoration(
              labelText: 'Категория',
              border: OutlineInputBorder(),
            ),
            items: categories
                .map((c) => DropdownMenuItem(value: c, child: Text(c)))
                .toList(),
            onChanged: (cat) => setState(() {
              _selectedCategory = cat;
              _expandedFamilies.clear();
            }),
          ),
        ),
        Expanded(child: _FamilyList(
          families: families,
          expanded: _expandedFamilies,
          onToggle: (fam) => setState(() {
            if (_expandedFamilies.contains(fam)) {
              _expandedFamilies.remove(fam);
            } else {
              _expandedFamilies.add(fam);
            }
          }),
        )),
      ],
    );
  }
}

class _CategoryList extends StatelessWidget {
  final List<String> categories;
  final String? selected;
  final ValueChanged<String> onSelect;

  const _CategoryList({
    required this.categories,
    required this.selected,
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
          trailing: isActive
              ? Icon(Icons.chevron_right, color: isDark ? Colors.blue.shade300 : Colors.blue)
              : null,
          onTap: () => onSelect(cat),
        );
      },
    );
  }
}

class _FamilyList extends StatelessWidget {
  final Map<String, dynamic> families;
  final Set<String> expanded;
  final ValueChanged<String> onToggle;

  const _FamilyList({
    required this.families,
    required this.expanded,
    required this.onToggle,
  });

  @override
  Widget build(BuildContext context) {
    if (families.isEmpty) {
      return const Center(child: Text('В этой категории пока нет моделей'));
    }

    final isDark = Theme.of(context).brightness == Brightness.dark;
    final familyNames = families.keys.toList()..sort();

    return ListView.builder(
      padding: const EdgeInsets.symmetric(vertical: 8),
      itemCount: familyNames.length,
      itemBuilder: (context, i) {
        final fam = familyNames[i];
        final variants = (families[fam] as List).cast<Map<String, dynamic>>();
        final isOpen = expanded.contains(fam);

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
          child: ExpansionTile(
            key: PageStorageKey(fam),
            initiallyExpanded: isOpen,
            onExpansionChanged: (_) => onToggle(fam),
            tilePadding: const EdgeInsets.symmetric(horizontal: 16),
            childrenPadding: const EdgeInsets.only(left: 16, right: 16, bottom: 12),
            title: Text(
              fam,
              style: const TextStyle(fontWeight: FontWeight.w600, fontSize: 15),
            ),
            subtitle: Text(
              '${variants.length} вариант${_plural(variants.length)}',
              style: const TextStyle(fontSize: 12, color: Colors.grey),
            ),
            children: variants.map((v) {
              final codes = (v['model_numbers'] as List?)?.cast<String>() ?? [];
              final variantName = v['variant'] as String? ?? '—';
              final released = v['released'] as String?;
              return Padding(
                padding: const EdgeInsets.symmetric(vertical: 4),
                child: Row(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Expanded(
                      flex: 3,
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            variantName,
                            style: const TextStyle(fontSize: 14),
                          ),
                          if (released != null)
                            Text(
                              released,
                              style: const TextStyle(fontSize: 11, color: Colors.grey),
                            ),
                        ],
                      ),
                    ),
                    const SizedBox(width: 12),
                    Expanded(
                      flex: 2,
                      child: codes.isEmpty
                          ? const Text('—', style: TextStyle(color: Colors.grey))
                          : Wrap(
                              spacing: 6,
                              runSpacing: 4,
                              children: codes
                                  .map((c) => Container(
                                        padding: const EdgeInsets.symmetric(
                                            horizontal: 8, vertical: 2),
                                        decoration: BoxDecoration(
                                          color: isDark
                                              ? Colors.blue.shade900.withOpacity(0.4)
                                              : Colors.blue.shade50,
                                          borderRadius: BorderRadius.circular(6),
                                        ),
                                        child: Text(
                                          c,
                                          style: TextStyle(
                                            fontSize: 12,
                                            fontFamily: 'monospace',
                                            color: isDark
                                                ? Colors.blue.shade200
                                                : Colors.blue.shade800,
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
        );
      },
    );
  }

  static String _plural(int n) {
    if (n % 10 == 1 && n % 100 != 11) return '';
    if (n % 10 >= 2 && n % 10 <= 4 && (n % 100 < 10 || n % 100 >= 20)) return 'а';
    return 'ов';
  }
}