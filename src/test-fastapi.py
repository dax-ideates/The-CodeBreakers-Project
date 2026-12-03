from fastapi import FastAPI, HTTPException, Path, status
from pydantic import BaseModel
from typing import Optional

users={
    1: {"name":"dax", "age": 19},
    2: {"name":"erm", "age":21}
}
app= FastAPI()

class User(BaseModel):
    name:str
    age:int

class UpdateUser(BaseModel):
    name: Optional[str]
    age : Optional[int]


@app.get("/")
def root():
    return {"message":"hi ngga"}


#GET
@app.get("/users/{user_id}")
def get_user(user_id: int):
    if user_id not in users:
        raise HTTPException(status_code=404, detail="the shit DNE in the db bruh")
    return users[user_id]

#POST
@app.post("/users/{user_id}", status_code= status.HTTP_201_CREATED)
def create_user(user_id:int, user: User):
    if user_id in users:
        raise HTTPException(status_code=201, detail="User already there bruh")
    users[user_id]= user.dict()
    return user

#PUT
@app.put("/users/{user_id}")
def update_user(user_id:int, user: UpdateUser):
    if user_id not in users:
        raise HTTPException(status_code=201, detail="user not there")

    current_user = users[user_id]

    if user.name is not None:
        current_user["name"] = user.name
    if user.age is not None:
        current_user["age"]=user.age
    return current_user

@app.get("/users/search/")
def search_user(name : Optional[str]=None):
    if not name:
        raise HTTPException(status_code=200, detail="not there nga")

    for user in users.values():                          #.value() creates a list of values of our dict users
        if user["name"]==name:
            return user

    raise HTTPException(status_code=200, detail="not there nga")
