from chord_model.tokenize.py_file_archieve.chord_parser import(
    split_bass,
    split_root,
    root_to_pitch_class,
    parse_suffix,
    parse_seventh,
    parse_ext_alt,
)

def chord_to_slots(chord:str)->dict:
    slots = {
        "root":None, 
        "qual":None, 
        "seventh":None, 
        "ext":None, 
        "alt":None, 
        "bass":None
        }
    
    body, bass_raw = split_bass(chord)          
    root, suffix = split_root(body) 
    slots["root"] = root_to_pitch_class(root)

    if bass_raw is None:                         # bassのnone処理
        slots["bass"] = "none"
    else:
        slots["bass"] = root_to_pitch_class(bass_raw)

    slots["qual"], rem = parse_suffix(suffix)
    slots["seventh"], rem = parse_seventh(slots["qual"], rem)
    slots["ext"], slots["alt"] = parse_ext_alt(rem)

    return slots 

def slots_to_tokens(slots: dict) -> list[str]:
    tokens = []
    tokens.append(f"<ROOT_{slots['root']}>")
    tokens.append(f"<QUAL_{slots['qual']}>")
    tokens.append(f"<SEVENTH_{slots['seventh']}>")
    tokens.append(f"<EXT_{slots['ext']}>")
    tokens.append(f"<ALT_{slots['alt']}>")
    tokens.append(f"<BASS_{slots['bass']}>")

    return tokens
