#include <bits/stdc++.h>
using namespace std;

namespace oj {
int number() { int x; if (!(cin >> x)) throw runtime_error("missing input"); return x; }
string text() {
    string s, bytes;
    cin >> s;
    for (size_t i=1; i<s.size(); i+=2) bytes += char(stoi(s.substr(i,2), nullptr, 16));
    return bytes;
}
template<class T> vector<T> arrayOf(T (*read)()) {
    int count = number();
    vector<T> values;
    values.reserve(count);
    while (count-- > 0) values.push_back(read());
    return values;
}
void emit(const string& value) {
    const char* hex = "0123456789abcdef";
    cout << '"';
    for (unsigned char c : value) {
        if (c < 32) cout << "\\u00" << hex[c >> 4] << hex[c & 15];
        else {
            if (c == '"' || c == '\\') cout << '\\';
            cout << c;
        }
    }
    cout << '"';
}
void emit(bool b) { cout << (b ? "true" : "false"); }
void emit(int v) { cout << v; }
template<class T> void emit(const vector<T>& items) {
    cout << '[';
    for (size_t i=0; i<items.size(); ++i) {
        if (i) cout << ',';
        emit(items[i]);
    }
    cout << ']';
}
}
