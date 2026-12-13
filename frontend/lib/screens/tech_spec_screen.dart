// frontend/lib/screens/tech_spec_screen.dart
import 'dart:async';
import 'dart:html' as html;
import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../services/api_service.dart';

class TechSpecScreen extends StatefulWidget {
  const TechSpecScreen({super.key});

  @override
  State<TechSpecScreen> createState() => _TechSpecScreenState();
}

class _TechSpecScreenState extends State<TechSpecScreen> {
  final TextEditingController _controller = TextEditingController();
  final TextEditingController _domainController = TextEditingController(); // ← новое поле
  final ScrollController _scrollController = ScrollController();

  bool _isLoading = false;
  String? _sessionId;
  String? _resultUrl;
  String? _error;
  String _status = 'idle'; // idle, pending, completed, error

  final List<_HistoryItem> _history = [];

  @override
  void dispose() {
    _controller.dispose();
    _domainController.dispose(); // ← не забываем
    _scrollController.dispose();
    super.dispose();
  }

  Future<void> _generate() async {
    final name = _controller.text.trim();
    final domain = _domainController.text.trim(); // ← читаем домен

    if (name.isEmpty) {
      setState(() => _error = 'Введите название товара');
      return;
    }

    setState(() {
      _isLoading = true;
      _error = null;
      _resultUrl = null;
      _status = 'pending';
    });

    try {
      final api = context.read<ApiService>();
      final res = await api.createTechSpec(
        productName: name,
        officialDomain: domain.isNotEmpty ? domain : null,
      );
      final sid = res['session_id'] as String;

      setState(() {
        _sessionId = sid;
        _history.insert(
          0,
          _HistoryItem(name: name, sessionId: sid, status: 'pending'),
        );
      });

      await _pollStatus(sid, name);
    } catch (e) {
      setState(() {
        _isLoading = false;
        _status = 'error';
        _error = e.toString();
      });
    }
  }

  Future<void> _pollStatus(String sessionId, String productName) async {
    final api = context.read<ApiService>();
    const maxAttempts = 60;
    for (int i = 0; i < maxAttempts; i++) {
      await Future.delayed(const Duration(seconds: 3));
      if (!mounted) return;

      try {
        final res = await api.getTechSpecStatus(sessionId);
        final st = res['status'] as String? ?? 'pending';

        if (st == 'completed') {
          setState(() {
            _isLoading = false;
            _status = 'completed';
            _resultUrl = res['result_url'] as String?;
            _updateHistory(sessionId, 'completed');
          });
          return;
        }

        if (st == 'error') {
          setState(() {
            _isLoading = false;
            _status = 'error';
            _error = res['error'] as String? ?? 'Неизвестная ошибка';
            _updateHistory(sessionId, 'error');
          });
          return;
        }

        setState(() => _status = st);
      } catch (e) {
        continue;
      }
    }

    if (!mounted) return;
    setState(() {
      _isLoading = false;
      _status = 'error';
      _error = 'Превышено время ожидания (3 минуты)';
      _updateHistory(sessionId, 'error');
    });
  }

  void _updateHistory(String sessionId, String status) {
    final idx = _history.indexWhere((h) => h.sessionId == sessionId);
    if (idx >= 0) {
      _history[idx] = _history[idx].copyWith(status: status);
    }
  }

  void _download(String url) {
    final base = ApiService.baseUrl.split('/api/v1').first;
    final fullUrl = url.startsWith('http') ? url : '$base$url';
    html.window.open(fullUrl, '_blank');
  }

  @override
  Widget build(BuildContext context) {
    final isDark = Theme.of(context).brightness == Brightness.dark;

    return Scaffold(
      backgroundColor: Theme.of(context).scaffoldBackgroundColor,
      appBar: AppBar(
        title: const Text('Техописания'),
        backgroundColor: Colors.transparent,
        elevation: 0,
      ),
      body: SafeArea(
        child: Center(
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 900),
            child: SingleChildScrollView(
              controller: _scrollController,
              padding: const EdgeInsets.symmetric(horizontal: 20, vertical: 24),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  // Заголовок
                  const Text(
                    'Техническое описание товара',
                    style: TextStyle(fontSize: 26, fontWeight: FontWeight.bold),
                  ),
                  const SizedBox(height: 6),
                  Text(
                    'Введите название товара — AI найдёт официальные ТТХ и соберёт PDF для таможни.',
                    style: TextStyle(
                      fontSize: 14,
                      color: isDark ? Colors.grey.shade400 : Colors.grey.shade700,
                    ),
                  ),
                  const SizedBox(height: 24),

                  // Контейнер с формой
                  Container(
                    padding: const EdgeInsets.all(16),
                    decoration: BoxDecoration(
                      color: Theme.of(context).cardColor,
                      borderRadius: BorderRadius.circular(16),
                      border: Border.all(
                        color: isDark ? Colors.grey.shade800 : Colors.grey.shade200,
                      ),
                    ),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        // Поле "Название"
                        TextField(
                          controller: _controller,
                          enabled: !_isLoading,
                          textInputAction: TextInputAction.next,
                          decoration: InputDecoration(
                            hintText: 'Например: Apple iPhone 18 Pro Max',
                            prefixIcon: const Icon(Icons.search),
                            border: OutlineInputBorder(
                              borderRadius: BorderRadius.circular(12),
                            ),
                            filled: true,
                            fillColor: isDark
                                ? Colors.grey.shade900
                                : Colors.grey.shade50,
                          ),
                        ),
                        const SizedBox(height: 12),

                        // Поле "Официальный домен"
                        TextField(
                          controller: _domainController,
                          enabled: !_isLoading,
                          textInputAction: TextInputAction.done,
                          onSubmitted: (_) => _generate(),
                          decoration: InputDecoration(
                            hintText: 'Официальный домен (необязательно). Например: shiftrobotics.io',
                            prefixIcon: const Icon(Icons.link),
                            border: OutlineInputBorder(
                              borderRadius: BorderRadius.circular(12),
                            ),
                            filled: true,
                            fillColor: isDark
                                ? Colors.grey.shade900
                                : Colors.grey.shade50,
                          ),
                        ),
                        const SizedBox(height: 8),

                        // Подсказка
                        Text(
                          'Совет: вводите название без цвета и объёма памяти. '
                          'Если знаете официальный сайт — укажите домен (например, apple.com).',
                          style: TextStyle(
                            fontSize: 12,
                            color: isDark
                                ? Colors.grey.shade500
                                : Colors.grey.shade600,
                          ),
                        ),
                        const SizedBox(height: 12),

                        // Кнопка "Сгенерировать"
                        Row(
                          children: [
                            Expanded(
                              child: ElevatedButton.icon(
                                onPressed: _isLoading ? null : _generate,
                                icon: _isLoading
                                    ? const SizedBox(
                                        width: 18,
                                        height: 18,
                                        child: CircularProgressIndicator(
                                          strokeWidth: 2,
                                          color: Colors.white,
                                        ),
                                      )
                                    : const Icon(Icons.auto_awesome),
                                label: Text(_isLoading
                                    ? 'Генерируем...'
                                    : 'Сгенерировать PDF'),
                                style: ElevatedButton.styleFrom(
                                  backgroundColor: Colors.blue.shade600,
                                  foregroundColor: Colors.white,
                                  padding: const EdgeInsets.symmetric(vertical: 16),
                                  shape: RoundedRectangleBorder(
                                    borderRadius: BorderRadius.circular(12),
                                  ),
                                ),
                              ),
                            ),
                          ],
                        ),
                      ],
                    ),
                  ),

                  const SizedBox(height: 20),

                  // Ошибка
                  if (_error != null) ...[
                    Container(
                      padding: const EdgeInsets.all(14),
                      decoration: BoxDecoration(
                        color: Colors.red.withOpacity(isDark ? 0.15 : 0.08),
                        borderRadius: BorderRadius.circular(12),
                        border: Border.all(
                          color: Colors.red.withOpacity(0.3),
                        ),
                      ),
                      child: Row(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          const Icon(Icons.error_outline, color: Colors.red, size: 20),
                          const SizedBox(width: 10),
                          Expanded(
                            child: Text(
                              _error!,
                              style: const TextStyle(color: Colors.red, fontSize: 13),
                            ),
                          ),
                        ],
                      ),
                    ),
                    const SizedBox(height: 16),
                  ],

                  // Результат
                  if (_status == 'completed' && _resultUrl != null) ...[
                    Container(
                      padding: const EdgeInsets.all(20),
                      decoration: BoxDecoration(
                        gradient: LinearGradient(
                          colors: [
                            Colors.green.withOpacity(isDark ? 0.2 : 0.1),
                            Colors.green.withOpacity(isDark ? 0.05 : 0.02),
                          ],
                          begin: Alignment.topLeft,
                          end: Alignment.bottomRight,
                        ),
                        borderRadius: BorderRadius.circular(16),
                        border: Border.all(
                          color: Colors.green.withOpacity(0.3),
                        ),
                      ),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Row(
                            children: [
                              const Icon(Icons.check_circle,
                                  color: Colors.green, size: 24),
                              const SizedBox(width: 10),
                              const Text(
                                'PDF готов',
                                style: TextStyle(
                                  fontSize: 16,
                                  fontWeight: FontWeight.bold,
                                ),
                              ),
                            ],
                          ),
                          const SizedBox(height: 8),
                          Text(
                            'Техописание сгенерировано. Скачайте файл:',
                            style: TextStyle(
                              fontSize: 13,
                              color: isDark
                                  ? Colors.grey.shade400
                                  : Colors.grey.shade700,
                            ),
                          ),
                          const SizedBox(height: 14),
                          SizedBox(
                            width: double.infinity,
                            child: ElevatedButton.icon(
                              onPressed: () => _download(_resultUrl!),
                              icon: const Icon(Icons.download),
                              label: const Text('Скачать PDF'),
                              style: ElevatedButton.styleFrom(
                                backgroundColor: Colors.green.shade600,
                                foregroundColor: Colors.white,
                                padding: const EdgeInsets.symmetric(vertical: 14),
                                shape: RoundedRectangleBorder(
                                  borderRadius: BorderRadius.circular(10),
                                ),
                              ),
                            ),
                          ),
                        ],
                      ),
                    ),
                    const SizedBox(height: 20),
                  ],

                  // История
                  if (_history.isNotEmpty) ...[
                    const SizedBox(height: 8),
                    Text(
                      'История за сессию',
                      style: TextStyle(
                        fontSize: 12,
                        fontWeight: FontWeight.bold,
                        color: isDark
                            ? Colors.grey.shade400
                            : Colors.grey.shade700,
                        letterSpacing: 1.2,
                      ),
                    ),
                    const SizedBox(height: 10),
                    ..._history.map((h) => _HistoryTile(
                          item: h,
                          onTap: h.status == 'completed'
                              ? () => _openExisting(h.sessionId)
                              : null,
                        )),
                  ],
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }

  void _openExisting(String sessionId) async {
    final api = context.read<ApiService>();
    try {
      final res = await api.getTechSpecStatus(sessionId);
      final url = res['result_url'] as String?;
      if (url != null) _download(url);
    } catch (_) {}
  }
}

class _HistoryItem {
  final String name;
  final String sessionId;
  final String status;

  _HistoryItem({
    required this.name,
    required this.sessionId,
    required this.status,
  });

  _HistoryItem copyWith({String? status}) => _HistoryItem(
        name: name,
        sessionId: sessionId,
        status: status ?? this.status,
      );
}

class _HistoryTile extends StatelessWidget {
  final _HistoryItem item;
  final VoidCallback? onTap;

  const _HistoryTile({required this.item, this.onTap});

  @override
  Widget build(BuildContext context) {
    final isDark = Theme.of(context).brightness == Brightness.dark;

    Color statusColor;
    IconData statusIcon;
    String statusText;

    switch (item.status) {
      case 'completed':
        statusColor = Colors.green;
        statusIcon = Icons.check_circle_outline;
        statusText = 'Готово';
        break;
      case 'error':
        statusColor = Colors.red;
        statusIcon = Icons.error_outline;
        statusText = 'Ошибка';
        break;
      default:
        statusColor = Colors.orange;
        statusIcon = Icons.hourglass_bottom;
        statusText = 'В обработке';
    }

    return Container(
      margin: const EdgeInsets.only(bottom: 8),
      decoration: BoxDecoration(
        color: Theme.of(context).cardColor,
        borderRadius: BorderRadius.circular(12),
        border: Border.all(
          color: isDark ? Colors.grey.shade800 : Colors.grey.shade200,
        ),
      ),
      child: ListTile(
        onTap: onTap,
        leading: Icon(statusIcon, color: statusColor),
        title: Text(
          item.name,
          maxLines: 1,
          overflow: TextOverflow.ellipsis,
          style: const TextStyle(fontSize: 14, fontWeight: FontWeight.w500),
        ),
        subtitle: Text(
          statusText,
          style: TextStyle(fontSize: 12, color: statusColor),
        ),
        trailing: item.status == 'completed'
            ? const Icon(Icons.download, size: 20)
            : null,
      ),
    );
  }
}