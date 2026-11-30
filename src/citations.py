import re
def extract_citations(answer):
    
    matches = re.findall(r"\[(S\d+)\]", answer)
    unique_matches = list(dict.fromkeys(matches))
    return unique_matches.update(matches)


def validate_citations(answer, citation_map ):
    ids=extract_citations(answer) 
    validity = {
        "valid": [],
        "invalid": []
    }
    
        #we need to search if this key exists in the list or no. lets iterate thru the list and we found then good
    for item in ids:
        if item in citation_map:
            validity["valid"].append(item)
        else:
            validity["invalid"].append(item)
    validity["is_valid"] = not validity["invalid"]
    validity["has_citations"] = bool(ids)
    return validity

def resolve_citations(answer, citation_map):
    check=validate_citations(answer, citation_map)
    wanted_list=check["valid"]
    resolved_dict={}
    for i in range(0,len(wanted_list),1):
        resolved_dict.update({
            wanted_list[i] : citation_map[wanted_list[i]]
        })
    return resolved_dict
        
    