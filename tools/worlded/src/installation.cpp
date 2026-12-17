#include "worlded/assets.hpp"
#include <algorithm>
#include <cctype>
#include <charconv>
#include <map>
#include <set>
#include <stdexcept>
#include <string_view>

namespace worlded {
namespace fs = std::filesystem;
namespace {
std::string lower(std::string value) {
    for (char& c : value) if (c >= 'A' && c <= 'Z') c += 'a' - 'A';
    return value;
}
// The CLI also indexes loose files and has no Qt dependency. Only their virtual
// names need NFC: macOS may enumerate decomposed names, but I/O needs the
// original path. No CP1252 character decomposes into more than a base + one mark.
std::string loose_name(const fs::path& relative, std::map<std::string, bool>& layer) {
    auto key = relative.generic_u8string();
    // Unicode 15.0 canonical mappings: singleton aliases of CP1252 characters
    // and their marks first, then all nontrivial NFD pairs for CP1252.
    static constexpr struct { std::string_view from, to; } forms[] = {
        {u8"\u0340", u8"\u0300"}, {u8"\u0341", u8"\u0301"},
        {u8"\u037e", ";"}, {u8"\u0387", u8"·"}, {u8"\u1fef", "\x60"},
        {u8"\u1ffd", u8"´"}, {u8"\u212a", "K"}, {u8"\u212b", u8"Å"},
        {u8"A\u0300", u8"À"}, {u8"E\u0300", u8"È"}, {u8"I\u0300", u8"Ì"}, {u8"O\u0300", u8"Ò"},
        {u8"U\u0300", u8"Ù"}, {u8"a\u0300", u8"à"}, {u8"e\u0300", u8"è"}, {u8"i\u0300", u8"ì"},
        {u8"o\u0300", u8"ò"}, {u8"u\u0300", u8"ù"}, {u8"A\u0301", u8"Á"}, {u8"E\u0301", u8"É"},
        {u8"I\u0301", u8"Í"}, {u8"O\u0301", u8"Ó"}, {u8"U\u0301", u8"Ú"}, {u8"Y\u0301", u8"Ý"},
        {u8"a\u0301", u8"á"}, {u8"e\u0301", u8"é"}, {u8"i\u0301", u8"í"}, {u8"o\u0301", u8"ó"},
        {u8"u\u0301", u8"ú"}, {u8"y\u0301", u8"ý"}, {u8"A\u0302", u8"Â"}, {u8"E\u0302", u8"Ê"},
        {u8"I\u0302", u8"Î"}, {u8"O\u0302", u8"Ô"}, {u8"U\u0302", u8"Û"}, {u8"a\u0302", u8"â"},
        {u8"e\u0302", u8"ê"}, {u8"i\u0302", u8"î"}, {u8"o\u0302", u8"ô"}, {u8"u\u0302", u8"û"},
        {u8"A\u0303", u8"Ã"}, {u8"N\u0303", u8"Ñ"}, {u8"O\u0303", u8"Õ"}, {u8"a\u0303", u8"ã"},
        {u8"n\u0303", u8"ñ"}, {u8"o\u0303", u8"õ"}, {u8"A\u0308", u8"Ä"}, {u8"E\u0308", u8"Ë"},
        {u8"I\u0308", u8"Ï"}, {u8"O\u0308", u8"Ö"}, {u8"U\u0308", u8"Ü"}, {u8"Y\u0308", u8"Ÿ"},
        {u8"a\u0308", u8"ä"}, {u8"e\u0308", u8"ë"}, {u8"i\u0308", u8"ï"}, {u8"o\u0308", u8"ö"},
        {u8"u\u0308", u8"ü"}, {u8"y\u0308", u8"ÿ"}, {u8"A\u030a", u8"Å"}, {u8"a\u030a", u8"å"},
        {u8"S\u030c", u8"Š"}, {u8"Z\u030c", u8"Ž"}, {u8"s\u030c", u8"š"}, {u8"z\u030c", u8"ž"},
        {u8"C\u0327", u8"Ç"}, {u8"c\u0327", u8"ç"},
    };
    bool composed = false;
    if (std::any_of(key.begin(), key.end(), [](unsigned char c) { return c >= 128; })) {
        for (const auto& form : forms) {
            for (auto pos = key.find(form.from); pos != std::string::npos;
                 pos = key.find(form.from, pos + form.to.size())) {
                key.replace(pos, form.from.size(), form.to);
                composed = true;
            }
        }
    }
    auto name = resource_name(utf8_cp1252(key));
    // Fail closed on new collisions within one layer, not ordinary overrides.
    auto [existing, inserted] = layer.emplace(name, composed);
    if (!inserted && (composed || existing->second))
        throw std::runtime_error("Ambiguous normalized loose resource name");
    return name;
}
fs::path child(const fs::path& root, const std::string& name) {
    if (fs::is_directory(root)) for (const auto& p : fs::directory_iterator(root))
        if (lower(p.path().filename().u8string()) == lower(name)) return p.path();
    return root / fs::u8path(name);
}
}
void Installation::add_archive(const fs::path& path) {
    auto archive = std::make_shared<Archive>(path);
    for (const auto& [name, entry] : archive->entries()) resources_[name].push_back({path, archive, entry.size,{}});
}
void Installation::add_directory(const fs::path& path) {
    if (!fs::is_directory(path)) return;
    std::map<std::string, bool> layer;
    for (fs::recursive_directory_iterator it(path), end; it != end; ++it) {
        auto relative = it->path().lexically_relative(path);
        auto first = lower(relative.begin()->u8string());
        if (first == "save" || first == "tigcache" || first == "screenshots" || first[0] == '.') {
            if (it->is_directory()) it.disable_recursion_pending();
            continue;
        }
        // Do not traverse redirected folders or saved game files.
        if (it->is_symlink()) continue;
        if (!it->is_regular_file()) continue;
        auto name = loose_name(relative, layer);
        resources_[name].push_back({it->path(), {}, it->file_size(),{}});
    }
}
Installation::Installation(const fs::path& game, const std::string& module) {
    if (fs::is_regular_file(game)) { add_archive(game); return; }
    if (!fs::is_directory(game)) throw std::runtime_error("Installation directory does not exist");
    auto tig = child(game, "tig.dat");
    if (fs::exists(tig)) add_archive(tig);
    // Root resources have lower priority than the game's DAT files in CE.
    for (const auto& folder : {"art", "proto", "mes", "rules", "scr", "dlg", "maps", "townmap", "worldmap"}) {
        auto directory = child(game, folder);
        if (!fs::is_directory(directory)) continue;
        std::map<std::string, bool> layer;
        for (fs::recursive_directory_iterator it(directory), end; it != end; ++it) {
            if (it->is_symlink() || !it->is_regular_file()) continue;
            auto name = loose_name(it->path().lexically_relative(game), layer);
            resources_[name].push_back({it->path(), {}, it->file_size(),{}});
        }
    }
    std::map<std::string, fs::path> archives;
    for (const auto& entry : fs::directory_iterator(game)) {
        auto name = lower(entry.path().filename().u8string());
        if (name.rfind("arcanum", 0) == 0 && entry.path().extension() != ""
            && lower(entry.path().extension().string()) == ".dat") archives[name] = entry.path();
    }
    for (const auto& [name, path] : archives) add_archive(path);
    add_directory(child(game, "data"));
    // Match modern_uap.c activation markers and repository precedence.
    auto marker=[&](const fs::path& path,const std::string& expected) {
        if(!fs::is_regular_file(path)) return false;
        auto data=read_file(path); return std::string(data.begin(),data.end())==expected;
    };
    fs::path active,hotfix; bool french=false,hotfixFrench=false;
    bool manual=fs::exists(child(game,"Arcanum5.dat"));
    if(!manual) for(const auto& lang : {"fr","en"}) {
        auto candidate=game/"modern-ui"/(std::string("uap-")+lang)/"active";
        if(marker(candidate/"ready",std::string("2.0.2-")+lang+"-1\n")) {active=candidate; french=std::string(lang)=="fr"; break;}
    }
    if(!active.empty()) {
        for(const auto& name : {"arcanum5.dat","arcanumxambient.dat","arcanumxanims1base.dat","arcanumxanims2dupes.dat","arcanumxanims3uap.dat","arcanumxraces.dat"})
            add_archive(child(active/"global",name));
        if(french) add_archive(child(active,"french-global.dat"));
        add_directory(child(active,"data"));
    }
    for(const auto& lang : {"fr","en"}) {
        bool fr=std::string(lang)=="fr";
        if(!manual && (active.empty() || french!=fr)) continue;
        auto candidate=manual ? game/"modern-ui"/"uap-hotfix"/lang/"active" : active/"hotfix";
        if((marker(candidate/"ready",std::string("1.2.0-")+lang+"-1\n")
            || marker(candidate/"ready",std::string("1.1.0-")+lang+"-1\n"))
            && fs::is_regular_file(child(candidate,"Arcanum8.dat"))
            && fs::is_regular_file(child(candidate,"Arcanum.PATCH8"))
            && (!fr || fs::is_regular_file(child(candidate,"french-module.dat")))) {hotfix=candidate;hotfixFrench=fr;break;}
    }
    if(!hotfix.empty()) add_archive(child(hotfix,"Arcanum8.dat"));
    auto modules = child(game, "modules");
    auto base = child(modules, module + ".dat");
    if (fs::exists(base)) add_archive(base);
    std::map<unsigned long, fs::path> patches;
    if (fs::is_directory(modules)) for (const auto& entry : fs::directory_iterator(modules)) {
        auto name = lower(entry.path().filename().u8string());
        auto prefix = lower(module) + ".patch";
        if (name.rfind(prefix, 0) != 0) continue;
        auto number = name.substr(prefix.size());
        if (!number.empty() && number.size() < 9 && std::all_of(number.begin(), number.end(), [](char c) { return c >= '0' && c <= '9'; }))
            patches.emplace(std::stoul(number), entry.path());
    }
    for (const auto& [number, path] : patches) add_archive(path);
    if(!active.empty()) {
        if(lower(module)=="arcanum") {
            add_archive(child(active/"modules","arcanum.patch1"));
            add_archive(child(active/"modules","arcanum.patch9"));
            if(french) add_archive(child(active,"french-module.dat"));
        } else if(lower(module)=="vormantown") add_archive(child(active/"modules","vormantown.patch9"));
    }
    if(!hotfix.empty() && lower(module)=="arcanum") {
        add_archive(child(hotfix,"Arcanum.PATCH8"));
        if(hotfixFrench) add_archive(child(hotfix,"french-module.dat"));
    }
    add_directory(child(modules, module));
    if (resources_.empty()) throw std::runtime_error("No Arcanum resources found in this directory");
}
bool Installation::contains(const std::string& name) const { return resources_.find(resource_name(name)) != resources_.end(); }
Bytes Installation::read(const std::string& name) const {
    auto normalized = resource_name(name);
    auto it = resources_.find(normalized);
    if (it == resources_.end()) throw std::runtime_error("Missing resource: " + name);
    const auto& source = it->second.back();
    if (source.generated) return *source.generated;
    return source.archive ? source.archive->read(normalized) : read_file(source.file);
}
std::size_t Installation::add_default_prototypes(const fs::path& directory) {
    std::set<unsigned> installed;
    for (const auto& [name,sources] : resources_) {
        (void)sources;
        if (name.rfind("proto/",0)!=0 || fs::path(name).extension()!=".pro") continue;
        unsigned id=0;
        if (std::from_chars(name.data()+6,name.data()+name.size(),id).ec==std::errc{}) installed.insert(id);
    }
    // Validate the entire output before publishing any entries.
    std::map<std::string,std::shared_ptr<const Bytes>> defaults;
    std::size_t decoded=0,total=0;
    for (const auto& entry : fs::directory_iterator(directory)) {
        if (entry.is_symlink() || !entry.is_regular_file()) throw std::runtime_error("Invalid generated prototype file");
        auto name=resource_name(utf8_cp1252(entry.path().filename().u8string()));
        if (fs::path(name).extension()!=".pro") throw std::runtime_error("Unexpected generated prototype extension");
        total+=entry.file_size();
        if(++decoded>10000 || total>resource_limit) throw std::runtime_error("Generated prototypes exceed the catalog limit");
        auto data=std::make_shared<const Bytes>(read_file(entry.path()));
        auto objects=read_objects(*data);
        unsigned id=0;
        if (std::from_chars(name.data(),name.data()+name.size(),id).ec!=std::errc{} || objects.size()!=1
            || !objects[0].prototype || objects[0].prototype_id!=id || !id)
            throw std::runtime_error("Invalid generated prototype");
        if (installed.insert(id).second) defaults.emplace("proto/"+name,std::move(data));
    }
    if (!decoded) throw std::runtime_error("Native generator produced no prototypes");
    for (const auto& [name,data] : defaults)
        resources_[name].push_back({fs::path("Built-in engine prototypes"),{},data->size(),data});
    return defaults.size();
}
}
