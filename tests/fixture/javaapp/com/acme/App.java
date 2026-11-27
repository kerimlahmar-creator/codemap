package com.acme;

import com.acme.service.UserService;
import java.util.List;

public class App {
    public static void main(String[] args) {
        UserService svc = new UserService();
        svc.load();
        Helper.run();
    }
}
